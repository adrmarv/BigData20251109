from flask import Flask, render_template, request, Response
import httpx
import pandas as pd
from datetime import datetime, timedelta, date
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.backends.backend_agg import FigureCanvasAgg as FigureCanvas
import io
import joblib
import logging
from functools import lru_cache


# =======================
# KONFIGURACJA
# =======================


from start_variables import *  # Importuje wszystkie zmienne z start_variables.py

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# =======================
# ŁADOWANIE MODELU
# =======================

try:
    model = joblib.load('model.pkl')
    scaler = joblib.load('model_scaler.pkl')
    logger.info("✅ Model i scaler załadowane")
except Exception as e:
    logger.error(f"❌ Błąd ładowania modelu: {e}")
    model = None
    scaler = None


# =======================
# SERWISY O DANYCH - pobieranie z api
# =======================
#pobierz dane o cenach złota z api NBP w g/PLN
@lru_cache(maxsize=32) #zapisz dane w cache jesli wywolana jest z tmyi samymi argumentami
def fetch_gold_prices(start_date: str, end_date: str):
    try:
        url = f"https://api.nbp.pl/api/cenyzlota/{start_date}/{end_date}/"
        response = httpx.get(url, timeout=HTTP_TIMEOUT) #eśli serwer nie odpowie w ciągu 5 sekund (czas ustawiony w HTTP_TIMEOUT), zostanie zgłoszony wyjątek Timeout i zostanie wyświetlony odpowiedni komunikat.
        response.raise_for_status()

        data_json = response.json()
        df = pd.DataFrame(data_json)
        df['data'] = pd.to_datetime(df['data'])
        df = df.sort_values('data')

        current_price = round(data_json[-1]['cena'], 2) ##wybiera ostatni słownik z tej listy i zaokragla do 2

        return df, current_price, len(data_json)

    except httpx.HTTPError as e:
        logger.error(f"Błąd API NBP: {e}")
        return pd.DataFrame(), 0, 0

#pobierz dane o cenach złota z api NBP o kursie USD/PLN
@lru_cache(maxsize=4) #zapisz dane w cache jesli wywolana jest z tmyi samymi argumentami
def get_usd_pln_rate():
    try:
        resp = httpx.get(
            "https://api.nbp.pl/api/exchangerates/rates/a/usd/",
            timeout=HTTP_TIMEOUT
        )
        resp.raise_for_status()
        return resp.json()['rates'][0]['mid']

    except httpx.HTTPError as e:
        logger.error(f"Błąd kursu USD: {e}")
        return 4.0


# =======================
# FUNKCJE DOTYCZACE PREDYKCJI I POBIERANIA DANYCH
# =======================

def make_prediction(df, usd_rate):
    # Sprawdza, czy DataFrame jest pusty lub czy model lub scaler nie zostały załadowane.
    # Jeśli tak, zwraca błąd.
    if df.empty or model is None or scaler is None:
        return None, "ERROR"

    try:
        # Pobiera ostatnie MODEL_INPUT_SIZE (u nas stała 5) cen ze zbioru danych i zamienia je na listę.
        last_prices = df['cena'].tail(MODEL_INPUT_SIZE).tolist()

        # Jeśli jest mniej niż MODEL_INPUT_SIZE cen, wypełnia brakujące miejsca średnią ceną.
        if len(last_prices) < MODEL_INPUT_SIZE:
            avg_price = df['cena'].mean()  # Oblicza średnią cenę z dostępnych danych.
            last_prices = [avg_price] * (MODEL_INPUT_SIZE - len(last_prices)) + last_prices  # Uzupełnia brakujące ceny.

        # Konwertuje ceny złota na jednostki gramów (OZ_TO_GRAMS) i przelicza na wartość w USD.
        converted = [(p * OZ_TO_GRAMS) / usd_rate for p in
                     last_prices]  # Przekształca ceny z PLN/g  na USD/OZ za uncje trojanska (zależne od kursu USD/PLN bierzemu aktualny dla uproszczenia).

        # Skalowanie danych wejściowych przy użyciu wcześniej załadowanego scalera.
        scaled = scaler.transform([converted])  # Przekształca dane wejściowe za pomocą skalera.

        # Przewidywanie wyników za pomocą modelu (np. klasyfikacji).
        prediction = model.predict(scaled)[0]  # Przewiduje wynik na podstawie danych wejściowych.

        # Pobiera prawdopodobieństwo dla każdej klasy (wzrost/spadek).
        probabilities = model.predict_proba(scaled)[0]  # Zwraca prawdopodobieństwo dla każdej klasy.

        # Przygotowuje wynik w postaci słownika zawierającego dane predykcji.
        result = {
            "prediction": int(prediction),  # Wynik predykcji (0 - spadek, 1 - wzrost).
            "grow_probability": float(probabilities[1]),  # Prawdopodobieństwo wzrostu (druga klasa w predykcji).
            "recommendation": "🟢 KUPUJ (wzrost)" if prediction == 1 else "🔴 SPRZEDAJ (spadek)",
            # Rekomendacja w zależności od predykcji.
            "confidence": f"{max(probabilities):.1%}",  # Pewność predykcji w procentach.
            "used_prices": last_prices  # Użyte ceny do przewidywania.
        }

        # Zwraca informację, czy należy kupować złoto (wzrost ceny) czy nie (spadek ceny).
        buy_gold = "TAK" if prediction == 1 else "NIE"  # Jeśli przewidywana cena rośnie, rekomendacja to "TAK".
        logger.info(f"Prediction result: {result}")  # Zapisuje wynik w logach zebysmy mogli sobie podejrzec pełne dane
        return result, buy_gold  # Zwraca wynik predykcji oraz decyzję o zakupie złota.

    except Exception as e:
        # Loguje wyjątek, jeśli wystąpił błąd w trakcie przewidywania.
        logger.error("Błąd predykcji", exc_info=True)  # Zapisuje błąd w logach.

        # Zwraca "ERROR" w przypadku wystąpienia problemu z przewidywaniem.
        return None, "ERROR"


# =======================
# FUNKCJE DOT GENEROWANIA WYKRESÓW
# =======================

def generate_plot(df, title, center_date=None):
    plt.style.use('dark_background')
    fig, ax = plt.subplots(figsize=(14, 7))

    ax.plot(df['data'], df['cena'], color='#FAD378', linewidth=3)

    if center_date:
        ax.axvline(x=center_date, color='#EF4444', linestyle='--')

    ax.set_title(title, fontsize=16)
    ax.set_xlabel('Data')
    ax.set_ylabel('Cena (PLN/g)')

    ax.xaxis.set_major_formatter(mdates.DateFormatter('%d.%m.%Y'))
    ax.xaxis.set_major_locator(mdates.WeekdayLocator(interval=1))
    plt.setp(ax.xaxis.get_majorticklabels(), rotation=45)

    ax.grid(True, alpha=0.3)
    fig.tight_layout()

    return fig


# =======================
# ROUTES
# =======================

@app.route('/plot')
def plot():
    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%d")

    df, _, _ = fetch_gold_prices(start_date, end_date)

    if df.empty:
        return "Brak danych"

    fig = generate_plot(df, "Cena złota - ostatnie 30 dni")

    output = io.BytesIO()
    FigureCanvas(fig).print_png(output)
    plt.close(fig)

    return Response(output.getvalue(), mimetype='image/png')


@app.route('/plotpast')
def plotpast():
    selected_date_str = request.args.get('date', datetime.now().strftime("%Y-%m-%d")) ##to słownik zawierający wszystkie parametry przekazane w zapytaniu HTTP w formie GET. Te parametry są zazwyczaj częścią adresu URL (np. ?date=2023-10-01),Jeśli parametr date nie zostanie przekazany w zapytaniu URL (np. gdy użytkownik odwiedza stronę bez parametru date), zostanie użyta domyślna wartość.

    try:
        center_date = date.fromisoformat(selected_date_str)
    except ValueError:
        center_date = date.today()

    start_date = (center_date - timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%d")
    end_date = min(center_date + timedelta(days=WINDOW_DAYS), date.today()).strftime("%Y-%m-%d")

    df, _, _ = fetch_gold_prices(start_date, end_date)

    if df.empty:
        return "Brak danych"

    fig = generate_plot(
        df,
        f"Wykres wokół {selected_date_str}",
        center_date=center_date
    )

    output = io.BytesIO()
    FigureCanvas(fig).print_png(output)
    plt.close(fig)

    return Response(output.getvalue(), mimetype='image/png')


@app.route('/', methods=['GET', 'POST']) #tutaj startowy  - ustawione co ma sie dziac przy otworzeniu strony http://127.0.0.1:5000
def index():
    usd_rate = get_usd_pln_rate()
    oz_to_g = 31.1035
    KiedyCenaUdostepniona = 'Ostatnia cena'  # Domyślnie 'Ostatnia cena'

    # Obsługa POST (jeśli użytkownik wybiera datę)
    if request.method == 'POST' and request.form.get('selected_date'):
        try:
            selected_end = date.fromisoformat(request.form['selected_date'])
            KiedyCenaUdostepniona = str(selected_end) + " cena"  # Zmieniamy na wybraną datę
        except ValueError:
            selected_end = date.today()
            KiedyCenaUdostepniona = 'Ostatnia cena'
    else:
        selected_end = date.today()

    selected_start = selected_end - timedelta(days=WINDOW_DAYS)

    # Pobierz dane o złocie
    df, current_price, days = fetch_gold_prices(
        selected_start.strftime("%Y-%m-%d"),
        selected_end.strftime("%Y-%m-%d")
    )

    # Predykcja
    prediction_result, buy_gold = make_prediction(df, usd_rate)

    # Renderowanie szablonu z przekazaniem zmiennych
    return render_template(
        'index.html',
        buy_gold=buy_gold,
        current_price=current_price,
        days=days,
        selected_date=selected_end.strftime("%Y-%m-%d"),
        when=selected_end.strftime("%d.%m.%Y"),
        KiedyCenaUdostepniona=KiedyCenaUdostepniona  # Przekazanie zmiennej KiedyCenaUdostepniona do szablonu
    )


# =======================
# START - uruchomienie aplikacji na adresie
# =======================

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)