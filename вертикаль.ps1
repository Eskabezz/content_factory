# вертикаль.ps1 — режет момент из видео, делает вертикаль 9:16 и пишет ХУК сверху.
# Работает на видеокарте (NVENC) -> процессор почти не трогается, ноут не греется.
#
# Примеры:
#   .\вертикаль.ps1 -In "исходники\фильм.mp4" -Start 00:12:30 -Dur 25 -Hook "Он не ожидал такого"
#   .\вертикаль.ps1 -In "исходники\клип.mp4" -Start 95 -Dur 18
#
# Start — откуда (секунды или 00:ММ:СС). Dur — длительность в секундах.
# Hook  — фраза сверху (необязательно). Out — путь результата (необязательно).

param(
    [Parameter(Mandatory=$true)][string]$In,
    [Parameter(Mandatory=$true)][string]$Start,
    [Parameter(Mandatory=$true)][string]$Dur,
    [string]$Hook = "",
    [string]$Out = "",
    [switch]$CPU
)

if (-not (Test-Path $In)) { Write-Host "Не нашёл файл: $In" -ForegroundColor Red; exit 1 }

if ([string]::IsNullOrWhiteSpace($Out)) {
    $name = [System.IO.Path]::GetFileNameWithoutExtension($In)
    $Out = Join-Path "готовое" ("{0}_вертикаль.mp4" -f $name)
}
$outDir = Split-Path $Out -Parent
if ($outDir -and -not (Test-Path $outDir)) { New-Item -ItemType Directory -Force -Path $outDir | Out-Null }

# Экранируем путь для фильтра ffmpeg (Windows): \ -> /, затем : -> \:
function Esc-Path([string]$p) { ($p -replace '\\','/') -replace ':','\:' }

# Перенос длинной фразы по словам (чтобы хук влезал в кадр)
function Wrap-Text([string]$t, [int]$max = 20) {
    $words = $t.Trim() -split '\s+'
    $lines = @(); $cur = ''
    foreach ($w in $words) {
        if ((($cur + ' ' + $w).Trim()).Length -le $max) { $cur = ($cur + ' ' + $w).Trim() }
        else { if ($cur) { $lines += $cur }; $cur = $w }
    }
    if ($cur) { $lines += $cur }
    return ($lines -join "`n")
}

$base = "[0:v]split=2[bg][fg];" +
        "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=20:5[bgb];" +
        "[fg]scale=1080:1920:force_original_aspect_ratio=decrease[fgs];" +
        "[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1"

if (-not [string]::IsNullOrWhiteSpace($Hook)) {
    # шрифт с поддержкой кириллицы (Arial Black -> Bold -> обычный)
    $font = @("C:\Windows\Fonts\ariblk.ttf","C:\Windows\Fonts\arialbd.ttf","C:\Windows\Fonts\arial.ttf") |
            Where-Object { Test-Path $_ } | Select-Object -First 1
    # текст хука пишем в UTF-8 файл (без BOM) — так ffmpeg рисует кириллицу корректно
    $hookFile = Join-Path $env:TEMP "zavod_hook.txt"
    [System.IO.File]::WriteAllText($hookFile, (Wrap-Text $Hook), (New-Object System.Text.UTF8Encoding($false)))
    $dt = "drawtext=fontfile='{0}':textfile='{1}':expansion=none:fontsize=64:fontcolor=white:" -f (Esc-Path $font), (Esc-Path $hookFile)
    $dt += "borderw=6:bordercolor=black:shadowcolor=black@0.6:shadowx=2:shadowy=2:line_spacing=12:x=(w-text_w)/2:y=150"
    $filter = "$base,$dt[v]"
} else {
    $filter = "$base[v]"
}

if ($CPU) {
    $venc = @("-c:v","libx264","-preset","veryfast","-crf","21")
    Write-Host "Кодирование: CPU (libx264)" -ForegroundColor Yellow
} else {
    $venc = @("-c:v","h264_nvenc","-preset","p5","-cq","23")
    Write-Host "Кодирование: видеокарта (h264_nvenc) — ноут почти не грузится" -ForegroundColor Green
}

$ffargs = @("-y","-ss",$Start,"-i",$In,"-t",$Dur,
            "-filter_complex",$filter,"-map","[v]","-map","0:a?",
            "-pix_fmt","yuv420p") + $venc + @("-c:a","aac","-b:a","128k",$Out)

if ($Hook) { Write-Host ("Хук: «{0}»" -f $Hook) -ForegroundColor Cyan }
Write-Host "Режу $In ($Start, +$Dur сек) -> $Out" -ForegroundColor Cyan
& ffmpeg -hide_banner -loglevel error -stats @ffargs

if ($LASTEXITCODE -eq 0 -and (Test-Path $Out)) {
    $mb = [math]::Round((Get-Item $Out).Length/1MB,1)
    Write-Host "Готово: $Out ($mb МБ)" -ForegroundColor Green
} else {
    Write-Host "Не получилось. Если дело в видеокарте — повтори с флагом -CPU" -ForegroundColor Red
}
