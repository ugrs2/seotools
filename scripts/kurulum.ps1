# seotools kurulumu (Windows): FreeCrawl (sabit sürüm) + Python bağımlılıkları.
# Çalıştırma (repo kökünde, PowerShell veya Git Bash):
#   powershell -ExecutionPolicy Bypass -File scripts\kurulum.ps1
# Tekrar çalıştırılabilir; mevcut kurulumu günceller.
$ErrorActionPreference = 'Stop'

# Önkoşullar bu pencere açıldıktan sonra kurulduysa registry'deki yeni PATH'i de gör
# (mevcut PATH korunur; sadece sona eklenir).
$env:Path = "$env:Path;" + [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
            [Environment]::GetEnvironmentVariable('Path', 'User')

$Root     = Split-Path -Parent $PSScriptRoot
$FcRepo   = 'https://github.com/kemalai/FreeCrawl-SEO-Tool.git'
$FcCommit = if ($env:FREECRAWL_COMMIT) { $env:FREECRAWL_COMMIT } else { '87f591c319050b59014c6d126869ad0769a112e9' }  # test edilen sürüm
$FcDir    = if ($env:SEOTOOLS_FREECRAWL) { $env:SEOTOOLS_FREECRAWL } else { Join-Path $Root 'vendor\FreeCrawl-SEO-Tool' }
$NodeMin  = [version]'22.19'   # FreeCrawl'ın kullandığı undici 8 bunu istiyor

function Need($cmd, $msg) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "'$cmd' bulunamadı. $msg" }
}

# Native komut çalıştırıcı. Windows PowerShell 5.1'de, çıktı yönlendirildiğinde (Claude Code, Görev
# Zamanlayıcı, '> log') native komutların stderr satırları 'Stop' altında betiği sonlandırır; git ve npm
# normal ilerleme mesajlarını stderr'e yazar. Bu yüzden burada yerel olarak 'Continue' kullanılıyor ve
# başarı yalnızca çıkış koduyla değerlendiriliyor. -Capture: stdout satırlarını döndürür.
function Native([string]$what, [scriptblock]$cmd, [switch]$Capture) {
    $ErrorActionPreference = 'Continue'
    $global:LASTEXITCODE = 0
    $out = @(& $cmd 2>&1 | ForEach-Object {
        if ($_ -is [System.Management.Automation.ErrorRecord]) { Write-Host $_.ToString() }
        elseif ($Capture) { $_ }
        else { Write-Host $_ }
    })
    if ($LASTEXITCODE -ne 0) { throw "$what başarısız (çıkış kodu $LASTEXITCODE)." }
    return $out
}

Need node 'Node.js 22 LTS kurun: https://nodejs.org (Windows Installer). Kurduktan sonra terminali/Claude Code''u yeniden açın.'
Need npm  'npm, Node.js ile gelir.'
Need git  'Git for Windows kurun: https://git-scm.com/download/win'

$nodeVer = [version]((Native 'node sürüm kontrolü' { node -p "process.versions.node" } -Capture | Select-Object -First 1).ToString().Trim())
if ($nodeVer -lt $NodeMin) { throw "Node.js $NodeMin+ gerekli (mevcut: $nodeVer). https://nodejs.org adresinden 22 LTS'in güncel sürümünü kurun." }

# Python: 'py -3', yoksa 'python'. Microsoft Store 'python' kısayolu çalışmaz; sürümü yazdırabilen ilk aday seçilir.
$PyExe = $null; $PyArgs = @(); $pyVer = $null
foreach ($cand in @(@('py', '-3'), @('python'))) {
    if (-not (Get-Command $cand[0] -ErrorAction SilentlyContinue)) { continue }
    $exe = $cand[0]; $extra = @($cand | Select-Object -Skip 1)
    try {
        # @(): tek satırlık çıktı düz string döner; o zaman $v[0] sürümün yalnızca ilk karakteri olur
        $v = @(Native 'python' { & $exe @extra -c "import sys; print('%d.%d' % sys.version_info[:2])" } -Capture)
        if ($v) { $pyVer = [version]("$($v[0])".Trim()); $PyExe = $exe; $PyArgs = $extra; break }
    } catch { continue }
}
if (-not $PyExe) {
    throw 'Python 3.11+ çalıştırılamadı. python.org''dan kurun ("Add python.exe to PATH" işaretli); Microsoft Store kısayolu yeterli değil.'
}
if ($pyVer -lt [version]'3.11') { throw "Python 3.11+ gerekli (mevcut: $pyVer)." }
Write-Host "Node $nodeVer, Python $pyVer ($PyExe $PyArgs)"

Write-Host "-> FreeCrawl ($FcCommit) -> $FcDir"
if (-not (Test-Path (Join-Path $FcDir '.git'))) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $FcDir) | Out-Null
    # core.longpaths: node_modules altındaki derin yollar 260 karakter sınırını aşabilir
    Native 'git clone' { git -c core.longpaths=true clone --filter=blob:none $FcRepo $FcDir }
}
Native 'git config' { git -C $FcDir config core.longpaths true }
Native 'git fetch' { git -C $FcDir fetch --quiet origin }
# --force: npm'in yeniden yazdığı package-lock.json sürüm değişimini engellemesin (vendor/ yönetilen kopya)
Native 'git checkout' { git -C $FcDir checkout --quiet --force $FcCommit }

# npm ci: node_modules'u silip lockfile'dan kurar; Windows .cmd kısayolları ve workspace bağlantıları
# her seferinde doğru oluşur (Linux'tan kopyalanmış node_modules dahil).
# --ignore-scripts: Electron ikili dosyasını indirmeyiz; sadece CLI ve MCP sunucusu derlenir.
Push-Location $FcDir
try {
    Native 'npm ci' { npm ci --ignore-scripts --no-audit --no-fund }
    Native 'TypeScript derlemesi' { npx tsc -b apps/cli packages/db packages/shared-types }
    Native 'MCP derlemesi' { npm run build:mcp }
} finally {
    Pop-Location
}
Write-Host "OK FreeCrawl CLI: $FcDir\apps\cli\dist\index.js"
Write-Host "OK FreeCrawl MCP: $FcDir\apps\mcp-server\dist\index.js"

Write-Host '-> Python ortamı (.venv)'
$Venv   = Join-Path $Root '.venv'
$VenvPy = Join-Path $Venv 'Scripts\python.exe'
if (Test-Path (Join-Path $Venv 'bin')) {
    Write-Host 'Linux/macOS''tan kopyalanmış .venv bulundu; yeniden oluşturuluyor.'
    Remove-Item -Recurse -Force $Venv
}
# Var olan venv'i yeniden oluşturmuyoruz: çalışan bir denetim python.exe'yi kilitliyor olabilir.
if (-not (Test-Path $VenvPy)) {
    Native 'python -m venv' { & $PyExe @PyArgs -m venv $Venv }
}
Native 'pip upgrade' { & $VenvPy -m pip install --quiet --disable-pip-version-check --upgrade pip }
Native 'pip install' { & $VenvPy -m pip install --quiet --disable-pip-version-check -r (Join-Path $Root 'requirements.txt') }
Write-Host 'OK Python bağımlılıkları kuruldu'

New-Item -ItemType Directory -Force -Path (Join-Path $Root 'data') | Out-Null
$Cfg = Join-Path $Root 'config\siteler.yaml'
if (-not (Test-Path $Cfg)) {
    Copy-Item (Join-Path $Root 'config\siteler.example.yaml') $Cfg
    Write-Host '-> config\siteler.yaml oluşturuldu; sitelerinizi ekleyin.'
}
Write-Host ''
Write-Host 'Sonraki adım: .venv\Scripts\python.exe -m seotools durum'
Write-Host 'Not: Node/Python/Git bu oturumda yeni kurulduysa Claude Code''u yeniden başlatın (MCP sunucusu PATH''teki node''u kullanır).'
