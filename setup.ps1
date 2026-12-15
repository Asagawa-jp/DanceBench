param([switch]$Offline,[switch]$SkipModels)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$dir=Join-Path $PSScriptRoot 'support'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
function Get-AssetDigest([string]$Path){
  $stream=[System.IO.File]::OpenRead($Path)
  $sha=[System.Security.Cryptography.SHA256]::Create()
  try {return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','')}
  finally {$stream.Dispose();$sha.Dispose()}
}
function Get-VerifiedAsset([string]$Name,[string]$Url,[string]$Hash){
  $file=Join-Path $dir $Name
  if(!(Test-Path -LiteralPath $file)){
    if($Offline){throw "Missing $file"}
    Write-Host "Downloading $Name"
    & curl.exe -fL --retry 2 --continue-at - $Url --output "$file.part"
    if($LASTEXITCODE){throw "Could not fetch $Name. Run setup again to resume."}
    if((Get-AssetDigest "$file.part") -ne $Hash){throw "Bad checksum for $Name.part. Inspect this file before retrying."}
    Move-Item -LiteralPath "$file.part" -Destination $file
  }
  if((Get-AssetDigest $file) -ne $Hash){throw "Checksum mismatch for $file"}
  return $file
}
$flow=Get-VerifiedAsset 'Flow.zip' 'https://github.com/xiaoerofficial021-collab/FlowHMR-Windows/releases/download/windows-v0.4.3/FlowHMR-Windows.zip' '950c420ec24210fdff648e7b37f2e9ce97e18a9fff0a4b66d77fca064d2aafd8'
$blend=Get-VerifiedAsset 'Blender.zip' 'https://download.blender.org/release/Blender4.5/blender-4.5.17-windows-x64.zip' '282b9bfc14065d6341c0d70d83992f80bde09d99e0099bff260c94bbec93803d'
$addon=Get-VerifiedAsset 'MMD.zip' 'https://github.com/MMD-Blender/blender_mmd_tools/releases/download/v4.5.14/mmd_tools-v4.5.14-bl4.2.zip' 'ed3b78184ae9862be0df04e2e147803d011ad067edd8c31029c92fb719e19a6f'
function Expand-SupportBundle($Archive,$Name){
  $target=Join-Path $dir $Name
  if(!(Test-Path -LiteralPath "$target\.complete")){
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    & tar.exe -xf $Archive -C $target
    if($LASTEXITCODE){throw "Cannot unpack $Name"}
    New-Item -ItemType File -Path "$target\.complete"|Out-Null
  }
}
Expand-SupportBundle $flow 'Flow'
Expand-SupportBundle $blend 'Blender'
$b=Join-Path $dir 'Blender\blender-4.5.17-windows-x64'
New-Item -ItemType Directory -Path "$b\portable" -Force|Out-Null
if(!(Test-Path -LiteralPath "$b\portable\extensions\user_default\mmd_tools\blender_manifest.toml")){
  & "$b\blender.exe" --background --command extension install-file --enable --repo user_default $addon
  if($LASTEXITCODE){throw 'MMD Tools install failed'}
}
$f=Join-Path $dir 'Flow\FlowHMR'
if(!(Test-Path -LiteralPath "$f\runtime\python.exe")){throw 'Missing FlowHMR runtime'}
if(!$Offline -and !$SkipModels){
  Push-Location -LiteralPath $f
  try {
    & '.\runtime\python.exe' -B tools/windows/download_models.py
    if($LASTEXITCODE){throw 'Model downloads incomplete. See the log above.'}
  } finally {Pop-Location}
}
Write-Host "Start $f\FlowHMR.exe to choose a runtime and import your licensed SMPL-H archive."
& "$f\runtime\python.exe" -X utf8 -B dance.py doctor
if($LASTEXITCODE){throw 'Environment check failed'}
