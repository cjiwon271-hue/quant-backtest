@echo off
chcp 65001 >nul
REM ==========================================================
REM 설치하기.bat : 더블클릭하면 이 앱에 필요한 라이브러리를 설치합니다.
REM ----------------------------------------------------------
REM  1) 이 파일이 있는 폴더로 이동
REM  2) 가상환경(venv)이 없으면 새로 만들기
REM  3) requirements.txt 목록 설치 (constraints.txt 로 pandas 3 유지)
REM  4) pykrx 는 따로 설치 (--no-deps : 딸린 라이브러리 자동 설치 끄기)
REM  5) 결과를 logs 폴더에 기록 (문제가 생기면 Claude 가 이 기록을 읽고 고칩니다)
REM
REM  다른 bat 파일에서 "call 설치하기.bat nopause" 로 부르면 마지막에 멈추지 않습니다.
REM ==========================================================

REM %~dp0 = 이 bat 파일이 들어 있는 폴더 경로
cd /d "%~dp0"
if not exist logs mkdir logs

REM 가상환경이 이미 있으면 바로 설치 단계로
if exist "venv\Scripts\python.exe" goto install
echo [안내] 가상환경이 없어서 새로 만듭니다...
python -m venv venv
if not exist "venv\Scripts\python.exe" py -m venv venv

:install
echo.
echo ==========================================================
echo   라이브러리를 설치하고 있어요. 1~5분 정도 걸려요.
echo   화면이 한동안 멈춘 것처럼 보여도 정상이니 창을 닫지 마세요.
echo ==========================================================
echo.

set PY=venv\Scripts\python.exe

REM pip 자체를 최신으로
"%PY%" -m pip install --upgrade pip --quiet > logs\install_log.txt 2>&1

REM [1] requirements.txt 설치. -c constraints.txt : pandas 를 옛날 버전으로 바꾸지 못하게 막음
echo [1/2] 기본 라이브러리 설치 중...
"%PY%" -m pip install -r requirements.txt -c constraints.txt >> logs\install_log.txt 2>&1
set RESULT1=%errorlevel%

REM [2] pykrx 따로 설치
echo [2/2] pykrx 설치 중...
"%PY%" -m pip install pykrx --no-deps >> logs\install_log.txt 2>&1
set RESULT2=%errorlevel%

REM 설치된 목록과 결과 기록
"%PY%" -m pip list > logs\pip_list.txt 2>&1
echo requirements=%RESULT1% pykrx=%RESULT2%> logs\install_result.txt

if not "%RESULT1%"=="0" goto fail
if not "%RESULT2%"=="0" goto fail

echo.
echo ==========================================================
echo   설치 완료!
echo ==========================================================
if /i "%~1"=="nopause" goto :eof
echo   이 창을 닫고 Claude 에게 "설치했어" 라고 알려 주세요.
pause
goto :eof

:fail
echo.
echo ==========================================================
echo   설치 중 문제가 생겼어요. Claude 에게 "설치 실패" 라고 알려 주세요.
echo   (기록: logs\install_log.txt)
echo ==========================================================
if /i "%~1"=="nopause" goto :eof
pause
