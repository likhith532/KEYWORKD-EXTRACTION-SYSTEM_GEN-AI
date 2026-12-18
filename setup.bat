@echo off
echo Setting up Keyword Extraction System...
python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m nltk.downloader punkt punkt_tab stopwords
if errorlevel 1 (
  echo Setup failed. Check the Python and network installation.
  pause
  exit /b 1
)
echo Setup complete. Run run.bat to start the app.
pause
