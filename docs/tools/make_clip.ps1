<#
.SYNOPSIS
  Cut an OBS recording into deck-ready clips: mp4 (deck), gif (pptx/notion), poster jpg (hwp report).

.EXAMPLE
  .\docs\tools\make_clip.ps1 -In C03_raw.mp4 -Name C03_merge_sequential -Start 00:01:12 -Duration 12
  .\docs\tools\make_clip.ps1 -In C01_raw.mp4 -Name C01_full_line -Start 5 -Duration 15 -Crop "1600:900:160:90"

  Needs ffmpeg on PATH:  winget install Gyan.FFmpeg
#>
param(
  [Parameter(Mandatory)] [string] $In,
  [Parameter(Mandatory)] [string] $Name,
  [string] $Start = "0",
  [Parameter(Mandatory)] [double] $Duration,
  [string] $Crop = "",            # ffmpeg crop w:h:x:y in source pixels, empty = full frame
  [int] $Width = 1280,            # mp4 width
  [int] $GifWidth = 960,
  [int] $GifFps = 12,
  [double] $Speed = 1.0,          # 2.0 = twice as fast (long transfers)
  [string] $OutDir = (Join-Path $PSScriptRoot "..\final\media"),
  [switch] $NoGif
)
$ErrorActionPreference = "Stop"
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
  throw "ffmpeg not found. Install: winget install Gyan.FFmpeg (then open a new terminal)"
}
if (-not (Test-Path $In)) { throw "Input not found: $In" }
New-Item -ItemType Directory -Force $OutDir | Out-Null
$OutDir = (Resolve-Path $OutDir).Path

$pre = @()
if ($Crop) { $pre += "crop=$Crop" }
if ($Speed -ne 1.0) { $pre += "setpts=PTS/$Speed" }
$preChain = if ($pre.Count) { ($pre -join ",") + "," } else { "" }

$mp4 = Join-Path $OutDir "$Name.mp4"
$gif = Join-Path $OutDir "$Name.gif"
$jpg = Join-Path $OutDir "${Name}_poster.jpg"
$srcDur = $Duration * $Speed   # seconds of source to read

# mp4: h264, no audio, plays inline in browsers and PowerPoint
ffmpeg -hide_banner -loglevel error -y -ss $Start -t $srcDur -i $In `
  -vf "${preChain}scale=${Width}:-2:flags=lanczos,fps=30" `
  -an -c:v libx264 -preset slow -crf 23 -pix_fmt yuv420p -movflags +faststart $mp4
if ($LASTEXITCODE) { throw "ffmpeg mp4 failed" }

# poster: middle frame of the finished clip
ffmpeg -hide_banner -loglevel error -y -ss ($Duration / 2) -i $mp4 -frames:v 1 -q:v 3 $jpg
if ($LASTEXITCODE) { throw "ffmpeg poster failed" }

if (-not $NoGif) {
  # gif: two-pass palette for clean colours, from the finished mp4
  ffmpeg -hide_banner -loglevel error -y -i $mp4 `
    -filter_complex "fps=$GifFps,scale=${GifWidth}:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle" `
    -loop 0 $gif
  if ($LASTEXITCODE) { throw "ffmpeg gif failed" }
}

$outs = @($mp4, $jpg)
if (-not $NoGif) { $outs += $gif }
Get-ChildItem $outs |
  Select-Object Name, @{n = "MB"; e = { [math]::Round($_.Length / 1MB, 2) } } |
  Format-Table -AutoSize
