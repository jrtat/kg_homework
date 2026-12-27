$ErrorActionPreference = 'Stop'

$name = 'kg-homework-neo4j'
$image = 'neo4j:5.26-community'
$password = if ($env:NEO4J_PASSWORD) { $env:NEO4J_PASSWORD } else { 'kg_homework_2026' }

$existing = docker ps -a --format '{{.Names}}' | Where-Object { $_ -eq $name }
if (-not $existing) {
    docker run -d --name $name `
        -p 7474:7474 -p 7687:7687 `
        -e "NEO4J_AUTH=neo4j/$password" `
        -e "NEO4J_server_memory_heap_initial__size=256m" `
        -e "NEO4J_server_memory_heap_max__size=512m" `
        -e "NEO4J_server_memory_pagecache_size=256m" `
        -v kg_homework_neo4j_data:/data `
        -v kg_homework_neo4j_logs:/logs `
        $image | Out-Null
    if ($LASTEXITCODE -ne 0) { throw '创建 Neo4j 容器失败。' }
} else {
    $running = docker ps --format '{{.Names}}' | Where-Object { $_ -eq $name }
    if (-not $running) {
        docker start $name | Out-Null
        if ($LASTEXITCODE -ne 0) { throw '启动 Neo4j 容器失败。' }
    }
}

$ready = $false
for ($i = 0; $i -lt 60; $i++) {
    python -c "from neo4j import GraphDatabase; d=GraphDatabase.driver('bolt://localhost:7687', auth=('neo4j','$password')); d.verify_connectivity(); d.close()" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $ready = $true
        break
    }
    Start-Sleep -Seconds 2
}
if (-not $ready) {
    throw 'Neo4j 在 120 秒内没有就绪，请检查 Docker 容器日志。'
}
Write-Host 'Neo4j 已就绪：http://localhost:7474（Bolt：bolt://localhost:7687）'
