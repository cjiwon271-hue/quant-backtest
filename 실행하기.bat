@echo off
chcp 65001 >nul
REM ==========================================================
REM 실행하기.bat : 더블클릭하면 웹앱이 실행되고 브라우저가 열립니다.
REM ----------------------------------------------------------
REM  - 앱 주소: http://localhost:8501
REM  - 앱을 끄려면 이 까만 창을 닫으면 됩니다.
REM  - 코드를 고친 뒤에는 브라우저에서 새로고침(F5)만 하면 반영됩니다.
REM ==========================================================

cd /d "%~dp0"

REM 라이브러리가 설치되지 않았으면 안내 후 종료
if not exist "venv\Scripts\streamlit.exe" goto noinstall

REM Streamlit 이 처음 실행될 때 이메일을 묻는 질문을 건너뛰기 위한 설정 파일
REM (질문에서 Enter 만 누른 것과 같은 효과)
if not exist "%USERPROFILE%\.streamlit" mkdir "%USERPROFILE%\.streamlit"
if not exist "%USERPROFILE%\.streamlit\credentials.toml" (
    echo [general]> "%USERPROFILE%\.streamlit\credentials.toml"
    echo email = "">> "%USERPROFILE%\.streamlit\credentials.toml"
)

echo.
echo ==========================================================
echo   앱을 실행합니다. 잠시 후 브라우저가 자동으로 열려요.
echo   주소: http://localhost:8501
echo   앱을 끄려면 이 창을 닫으세요.
echo ==========================================================
echo.

"venv\Scripts\python.exe" -m streamlit run app.py
pause
goto :eof

:noinstall
echo.
echo [안내] 라이브러리가 아직 설치되지 않았어요. 먼저 설치하기.bat 을 더블클릭해 주세요.
pause
