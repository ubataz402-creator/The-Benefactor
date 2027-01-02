@echo off
title The Benefactor Discord bot
cd /d "%~dp0"
python -c "import discord, sys; sys.exit(0 if discord.version_info >= (2, 4) else 1)" >nul 2>&1
if errorlevel 1 (
  echo The bot needs a recent discord.py package. Installing it now ...
  python -m pip install -U discord.py
)
python benefactor_bot.py
echo.
echo The bot has stopped.
pause
