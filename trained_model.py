#Import potrzebnych bibliotek
# pandas (pd) — do pracy z tabelami (np. wczytanie danych z pliku CSV).
# numpy (np) — do liczb i tablic (np. obliczenia i przekształcenia danych).
# RandomForestClassifier — to “las drzew decyzyjnych”, czyli model, który podejmuje decyzje, patrząc na wiele prostych reguł.
# StandardScaler — do “wyrównywania” danych (np. żeby liczby nie miały bardzo różnych skali).
# kagglehub — do pobierania gotowych zestawów danych z portalu Kaggle.
# os — do pracy z plikami i folderami.
# Joblib - służy do zapisywania i wczytywania modeli uczenia maszynowego.

import pandas as pd
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler
import kagglehub
import os
import joblib

# Ustawienia okna czasowego (łatwo zmieniać)
window = 5

print("🚀 START ANALIZY PREDYKCJI CEN ZŁOTA")

# 1. POBRANIE DANYCH Z KAGGLE I PRZYPISANIE DO ZMIENNEJ TYPU DATAFRAME
try:
    path = kagglehub.dataset_download("sahilwagh/gold-stock-prices")
    csv_file = [f for f in os.listdir(path) if f.endswith('.csv')][0]
    df = pd.read_csv(os.path.join(path, csv_file))
    print("✅ Dane pobrane z Kaggle")
except Exception as e:
    print(f"❌ Błąd pobierania: {e}")
    exit(1)

# Przetwarzanie daty i sortowanie
df['Date'] = pd.to_datetime(df['Date'])
df = df.sort_values('Date').reset_index(drop=True)
print(f"✅ Dane z {len(df)} dni")
print(df.head())

# 2. PODZIAŁ DANYCH NA PRZEDZIAŁY 5-DNIOWE + ETYKIETY (WZROST=1, SPADEK=0)
def create_windows(df, window=5):
    X, y = [], []
    for i in range(window, len(df)-1):
        ostatnie_5 = df['Close'].iloc[i-window:i].values
        target = 1 if df['Close'].iloc[i+1] > df['Close'].iloc[i] else 0
        X.append(ostatnie_5)
        y.append(target)
    return np.array(X), np.array(y)

X_5dni, y_5dni = create_windows(df, window)
print(f"✅ {len(X_5dni)} okien po {window} dni\n")

# 3. DZIELENIE NA TRENINGOWE (80%) I TESTOWE
split = int(len(X_5dni) * 0.80)
X_train, y_train = X_5dni[:split], y_5dni[:split]
X_test, y_test = X_5dni[split:], y_5dni[split:]

# 4. SKALOWANIE DANYCH (normalizacja dla modelu)
scaler = StandardScaler()
X_train_scaled = scaler.fit_transform(X_train)
X_test_scaled = scaler.transform(X_test)

print("Ustawiamy parametry treningu modelu...")
model = RandomForestClassifier(
    n_estimators=4000,
    max_depth=min(30, window // 2 + 3),
    min_samples_split=max(5, window // 4),
    min_samples_leaf=max(2, window // 8),
    max_features=min(4, max(2, window // 3)),
    oob_score=True, bootstrap=True,
    max_samples=min(0.8, 0.9 - window / 200),
    random_state=42, n_jobs=-1
)

print("Trening modelu...\n")
model.fit(X_train_scaled, y_train)

# 5. TEST MODELU
y_pred = model.predict(X_test_scaled)
accuracy = (y_pred == y_test).mean()
print(f"Informacje o wytrenowanym modelu:")

print(f"🟢 WZROSTY: {(y_pred[y_test==1] == 1).mean():.1%}")
print(f"🔴 SPADEKI: {(y_pred[y_test==0] == 0).mean():.1%}\n")

# 6. TOP 5 DNI - pokazuje waznosc ktore dni wplywaja na wlasciwa predykcje (TYLKO POPRAWNE STRZAŁY)
print("\n🔍 TOP 5 DNI W POPRAWNYCH PREDYKCJACH:")

# Filtruj TYLKO poprawne predykcje
poprawne_idx = y_pred == y_test
X_test_poprawne = X_test_scaled[poprawne_idx]

if len(X_test_poprawne) > 0:
    # Oblicz ważność TYLKO na poprawnych próbkach
    from sklearn.inspection import permutation_importance

    result = permutation_importance(model, X_test_poprawne,
                                    y_test[poprawne_idx],
                                    n_repeats=10, random_state=42, n_jobs=-1)

    for i, imp in enumerate(result.importances_mean):
        print(f"   Tylko poprawne predykcje - Dzień {-5 + i}: {imp:.1%}")
else:
    print("Brak poprawnych predykcji do analizy!")

# 7. ZAPIS MODELU
print("\n💾 Zapis modelu...")
joblib.dump(model, 'model.pkl', compress=3)
joblib.dump(scaler, 'model_scaler.pkl')
print("✅ MODEL ZAPISANY\n")

# 8. PREDYKCJA NA JUTRO
last_window = X_5dni[-1:]
last_scaled = scaler.transform(last_window)
pred = model.predict(last_scaled)[0]
prob = model.predict_proba(last_scaled)[0]

print(f"🔮 PREDYKCJA NA JUTRO (na podstawie ostatnich {window} dni):")
print(f"   {'🟢 WZROST' if pred == 1 else '🔴 SPADEK'}")
print(f"   Pewność: {max(prob):.1%}")
print("🚀 KONIEC ANALIZY")
