# seotools kurulumu (Windows): FreeCrawl (sabit sürüm) + Python bağımlılıkları.
# Çalıştırma (repo kökünde):
#   powershell -ExecutionPolicy Bypass -File scripts\kurulum.ps1
# Tekrar çalıştırılabilir; mevcut kurulumu günceller.
$ErrorActionPreference = 'Stop'

$Root     = Split-Path -Parent $PSScriptRoot
$FcRepo   = 'https://github.com/kemalai/FreeCrawl-SEO-Tool.git'
$FcCommit = if ($env:FREECRAWL_COMMIT) { $env:FREECRAWL_COMMIT } else { '87f591c319050b59014c6d126869ad0769a112e9' }  # test edilen sürüm
$FcDir    = if ($env:SEOTOOLS_FREECRAWL) { $env:SEOTOOLS_FREECRAWL } else { Join-Path $Root 'vendor\FreeCrawl-SEO-Tool' }

function Need($cmd, $msg) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "'$cmd' bulunamadı. $msg" }
}
# PowerShell 5.1'de native komutların hata kodu istisna üretmez; her adımı kontrol ediyoruz.
function Run($what) {
    if ($LASTEXITCODE -ne 0) { throw "$what başarısız (çıkış kodu $LASTEXITCODE)." }
}

Need node 'Node.js 22.15+ kurun: https://nodejs.org (LTS, Windows Installer).'
Need npm  'npm, Node.js ile gelir.'
Need git  'Git for Windows kurun: https://git-scm.com/download/win'

$nodeVer = (node -p "process.versions.node").Trim().Split('.')
if ([int]$nodeVer[0] -lt 22 -or ([int]$nodeVer[0] -eq 22 -and [int]$nodeVer[1] -lt 15)) {
    throw "Node.js 22.15+ gerekli (mevcut: $(node -v))."
}

# Python: önce 'py' başlatıcısı, yoksa 'python'
$Py = $null
if (Get-Command py -ErrorAction SilentlyContinue) { $Py = @('py', '-3') }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $Py = @('python') }
else { throw 'Python 3.11+ bulunamadı: https://www.python.org/downloads/windows/ ("Add python.exe to PATH" işaretli).' }
$PyExe = $Py[0]; $PyArgs = @($Py | Select-Object -Skip 1)
$pyVer = (& $PyExe @PyArgs -c "import sys; print('%d.%d' % sys.version_info[:2])").Trim()
if ([version]$pyVer -lt [version]'3.11') { throw "Python 3.11+ gerekli (mevcut: $pyVer)." }

Write-Host "-> FreeCrawl ($FcCommit) -> $FcDir"
if (-not (Test-Path (Join-Path $FcDir '.git'))) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $FcDir) | Out-Null
    # core.longpaths: node_modules altındaki derin yollar 260 karakter sınırını aşabilir
    git -c core.longpaths=true clone --filter=blob:none $FcRepo $FcDir; Run 'git clone'
}
git -C $FcDir config core.longpaths true
git -C $FcDir fetch --quiet origin; Run 'git fetch'
git -C $FcDir checkout --quiet $FcCommit; Run 'git checkout'

# --ignore-scripts: Electron ikili dosyasını indirmeyiz; sadece CLI ve MCP sunucusu derlenir.
Push-Location $FcDir
try {
    npm install --ignore-scripts --no-audit --no-fund; Run 'npm install'
    npx tsc -b apps/cli packages/db packages/shared-types; Run 'TypeScript derlemesi'
    npm run build:mcp; Run 'MCP derlemesi'
} finally {
    Pop-Location
}
Write-Host "OK FreeCrawl CLI: $FcDir\apps\cli\dist\index.js"
Write-Host "OK FreeCrawl MCP: $FcDir\apps\mcp-server\dist\index.js"

Write-Host '-> Python ortamı (.venv)'
$Venv = Join-Path $Root '.venv'
& $PyExe @PyArgs -m venv $Venv; Run 'python -m venv'
$VenvPy = Join-Path $Venv 'Scripts\python.exe'
& $VenvPy -m pip install --quiet --upgrade pip; Run 'pip upgrade'
& $VenvPy -m pip install --quiet -r (Join-Path $Root 'requirements.txt'); Run 'pip install'
Write-Host 'OK Python bağımlılıkları kuruldu'

$Cfg = Join-Path $Root 'config\siteler.yaml'
if (-not (Test-Path $Cfg)) {
    Copy-Item (Join-Path $Root 'config\siteler.example.yaml') $Cfg
    Write-Host '-> config\siteler.yaml oluşturuldu; sitelerinizi ekleyin.'
}
Write-Host ''
Write-Host 'Sonraki adım: .venv\Scripts\python.exe -m seotools durum'
