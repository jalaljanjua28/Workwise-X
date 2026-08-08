$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".venv")) {
    py -3 -m venv .venv
}
& .\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt

if (-not (Test-Path ".env")) {
    Copy-Item .env.example .env
    $secret = python -c "import secrets; print(secrets.token_urlsafe(48))"
    (Get-Content .env -Raw).Replace(
        "SESSION_SECRET=replace-with-a-long-random-string",
        "SESSION_SECRET=$secret"
    ) | Set-Content .env -NoNewline
    Write-Host "Created .env. Add OPENAI_API_KEY only if you want live AI and voice."
}
New-Item -ItemType Directory -Force -Path local-data | Out-Null
uvicorn app.main:app --host 127.0.0.1 --port $(if ($env:PORT) {$env:PORT} else {8080}) --reload
