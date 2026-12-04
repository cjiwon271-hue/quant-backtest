@echo off
chcp 65001 >nul
REM ==========================================================
REM 테스트하기.bat : 데이터 + 전략 + 백테스트 계산 + 웹앱 자동 클릭을 시험합니다.
REM  - 라이브러리가 아직 없으면 설치하기.bat 을 먼저 실행합니다.
REM  - 결과는 logs\test_data_result.txt, logs\test_strategies_result.txt 에 저장됩니다.
REM ==========================================================

cd /d "%~dp0"
if not exist logs mkdir logs

REM 파이썬이 한글을 깨지지 않게 출력하도록 설정
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8

if not exist "venv\Scripts\python.exe" goto novenv

REM yfinance 나 pykrx 가 없으면 설치부터 (nopause : 설치가 끝나도 멈추지 않고 바로 테스트로)
if not exist "venv\Lib\site-packages\yfinance" call 설치하기.bat nopause
if not exist "venv\Lib\site-packages\pykrx" call 설치하기.bat nopause

echo.
echo ==========================================================
echo   데이터 테스트를 시작합니다. 30초~1분 정도 걸려요.
echo ==========================================================
"venv\Scripts\python.exe" tests\test_data.py
echo.
echo ==========================================================
echo   전략 테스트를 시작합니다.
echo ==========================================================
"venv\Scripts\python.exe" tests\test_strategies.py
echo.
echo ==========================================================
echo   백테스트 계산 테스트를 시작합니다.
echo ==========================================================
"venv\Scripts\python.exe" tests\test_backtest.py
echo.
echo ==========================================================
echo   코드 검토 회귀 테스트를 시작합니다.
echo ==========================================================
"venv\Scripts\python.exe" tests\test_review.py
echo.
echo ==========================================================
echo   최적화 기능(학습/검증, 워크포워드, 시장 비교) 테스트를 시작합니다.
echo ==========================================================
"venv\Scripts\python.exe" tests\test_validation.py
echo.
"venv\Scripts\python.exe" tests\test_optimization.py
echo.
echo ==========================================================
echo   리스크 기능 테스트를 시작합니다.
echo ==========================================================
"venv\Scripts\python.exe" tests\test_risk.py
echo.
echo ==========================================================
echo   전략 실험실 테스트를 시작합니다.
echo ==========================================================
"venv\Scripts\python.exe" tests\test_lab.py
echo.
echo ==========================================================
echo   시세 탭 계산 테스트를 시작합니다.
echo ==========================================================
"venv\Scripts\python.exe" tests\test_market.py
echo.
echo ==========================================================
echo   차트 · 코인 데이터 테스트를 시작합니다.
echo ==========================================================
"venv\Scripts\python.exe" tests\test_tvchart.py
echo.
echo ==========================================================
echo   포트폴리오 위험 분석 테스트를 시작합니다.
echo ==========================================================
"venv\Scripts\python.exe" tests\test_portfolio.py
"venv\Scripts\python.exe" tests\test_portfolio_lab.py
"venv\Scripts\python.exe" tests\test_options.py
"venv\Scripts\python.exe" tests\test_chart_time.py
echo.
echo ==========================================================
echo   웹앱 자동 클릭 테스트를 시작합니다. 1~2분 걸려요.
echo ==========================================================
"venv\Scripts\python.exe" tests\test_app.py
echo.
echo   끝났어요! 이 창을 닫고 Claude 에게 "테스트했어" 라고 알려 주세요.
pause
goto :eof

:novenv
echo [안내] venv 폴더가 없어요. Claude 에게 알려 주세요.
pause
