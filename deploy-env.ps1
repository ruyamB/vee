# Copies your backend/.env into Vercel's production environment. Run it yourself, in this folder:
#   .\deploy-env.ps1
# It skips settings that only make sense on your PC (Ollama / Small Qwen) and empty values,
# and adds MESSAGES_KEY from backend\messages.key.
$skip = 'SMALL_QWEN', 'SMALL_QWEN_MODEL', 'SMALL_QWEN_ONLY', 'SMALL_QWEN_ADULT', 'OLLAMA_URL', 'DATABASE_PATH'
$vars = @{}
foreach ($line in Get-Content "$PSScriptRoot\backend\.env") {
    if ($line -match '^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$' -and $Matches[2] -ne '' -and $skip -notcontains $Matches[1]) {
        $vars[$Matches[1]] = $Matches[2]
    }
}
$vars['MESSAGES_KEY'] = (Get-Content -Raw "$PSScriptRoot\backend\messages.key").Trim()
foreach ($name in $vars.Keys | Sort-Object) {
    Write-Host "setting $name"
    $vars[$name] | vercel env add $name production --force | Out-Null
}
Write-Host "done: $($vars.Count) variables set"
