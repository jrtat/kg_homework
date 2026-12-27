$ErrorActionPreference = 'Stop'
$name = 'kg-homework-neo4j'
$running = docker ps --format '{{.Names}}' | Where-Object { $_ -eq $name }
if ($running) {
    docker stop $name | Out-Null
    Write-Host 'Neo4j 演示容器已停止（数据卷保留）。'
} else {
    Write-Host 'Neo4j 演示容器当前未运行。'
}
