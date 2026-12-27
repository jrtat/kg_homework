param(
    [ValidateSet('5', '6', '10')]
    [string]$Figure = '5'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    if ($Figure -eq '10') {
        python src/verify.py
        exit $LASTEXITCODE
    }

    $tmp = Join-Path $env:TEMP 'kg_homework_a2_console.txt'
    python src/reason.py | Out-File -FilePath $tmp -Encoding utf8
    if ($LASTEXITCODE -ne 0) { throw 'reason.py 运行失败。' }

    if ($Figure -eq '5') {
        # 规则 + 14 轮迭代，正好 29 行
        Get-Content $tmp -Encoding UTF8 -TotalCount 29
    } else {
        # 派生关系计数 + 样例，共 52 行
        Get-Content $tmp -Encoding UTF8 -Tail 52
    }
} finally {
    Pop-Location
}
