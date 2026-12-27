$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    python -c "import neo4j" 2>$null
    if ($LASTEXITCODE -ne 0) {
        throw '缺少 neo4j Python 驱动，请先执行：python -m pip install -r requirements.txt'
    }

    & "$PSScriptRoot\start_neo4j.ps1"

    python src/load_kg.py --reset
    if ($LASTEXITCODE -ne 0) { throw '导入《祝福》知识图谱失败。' }

    python src/check_kg.py
    if ($LASTEXITCODE -ne 0) { throw '作业一检查失败。' }

    python src/reason.py
    if ($LASTEXITCODE -ne 0) { throw '作业二推理失败。' }

    python src/verify.py
    if ($LASTEXITCODE -ne 0) { throw '最终校验失败。' }

    Write-Host '全部步骤完成。'
} finally {
    Pop-Location
}
