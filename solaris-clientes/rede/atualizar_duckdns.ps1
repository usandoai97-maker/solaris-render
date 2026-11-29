# Atualiza o nome DuckDNS com o IP publico atual.
# Credenciais vem das variaveis DUCKDNS_DOMAIN e DUCKDNS_TOKEN.
$domain = $env:DUCKDNS_DOMAIN
$token = $env:DUCKDNS_TOKEN

if (-not $domain -or -not $token) {
    Write-Output "Defina DUCKDNS_DOMAIN e DUCKDNS_TOKEN no ambiente."
    exit 1
}

try {
    $ip4 = (Invoke-WebRequest -Uri "https://api.ipify.org" -UseBasicParsing -TimeoutSec 15).Content.Trim()
    $ip6 = (Get-NetIPAddress -AddressFamily IPv6 |
        Where-Object { $_.IPAddress -notmatch '^(fe80|::1|fc|fd)' } |
        Select-Object -First 1).IPAddress
    $url = "https://www.duckdns.org/update?domains=$domain&token=$token&ip=$ip4"
    if ($ip6) { $url += "&ipv6=$ip6" }
    $resposta = [string](Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 15).Content
    $resposta = $resposta.Trim()
    Write-Output "$((Get-Date).ToString('dd/MM HH:mm:ss')) IPv4 $ip4 IPv6 $ip6 -> $resposta"
} catch {
    Write-Output "Falha: $($_.Exception.Message)"
}
