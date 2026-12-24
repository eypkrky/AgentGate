@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set AGENTGATE_TEST_POSTGRES=
set AGENTGATE_ISSUER=
set AGENTGATE_DB=
set AGENTGATE_STORE=
set DATABASE_URL=sqlite://
if not exist ".venv\Scripts\python.exe" (
  echo Once Kurulum.bat dosyasini calistirin.
  pause
  exit /b 1
)
echo Kiyi Kahve - cevrimdisi odeme kontrolleri
echo iyzico hesabina baglanilmaz. Kart veya anahtar gerekmez.
echo Siparis, imza, tutar, tekrar, sure asimi ve stok testleri calisiyor.
".venv\Scripts\python.exe" -B -m pytest tests/test_payments.py -q -p no:cacheprovider --tb=short
if errorlevel 1 (
  echo Odeme kontrollerinden biri tamamlanamadi.
  pause
  exit /b 1
)
echo Yerel odeme kontrolleri basarili. iyzico sandbox icin Iyzico-Test.bat kullanin.
pause
endlocal
