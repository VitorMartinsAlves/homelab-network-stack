# Homelab Network Stack

DNS local e proxy reverso para redes domésticas, com Technitium DNS Server e Nginx Proxy Manager. Não requer domínio público, banco externo ou encaminhamento de portas no roteador.

## Instalação

Requisitos: Linux, Docker Engine local com Compose v2.24+, Python 3.9+ e IPv4 fixo/reservado no DHCP. O exemplo usa o IP 192.168.15.30 e o domínio home.arpa (RFC 8375).

Antes de instalar, confira as portas (53 TCP/UDP, 80, 443, 81 e 15380). Se já utiliza outro DNS ou proxy, faça backup de seus dados e pare somente os serviços conflitantes. Não remova volumes antigos.

```bash
sudo ss -lntup
docker ps --format 'table {{.Names}}\t{{.Ports}}'
git clone https://github.com/VitorMartinsAlves/homelab-network-stack.git
cd homelab-network-stack
python3 scripts/setup.py --ip 192.168.15.30 --email admin@example.com
```

O script gera um .env com permissões 0600 e senhas aleatórias, sobe os dois containers e cria a zona primária e os registros DNS. Um .env existente é preservado; edite-o antes de repetir a instalação. Use chmod 600 .env caso tenha criado o arquivo manualmente. Argumentos diferentes dos valores efetivos serão rejeitados. O script valida o IP local, portas, domínio e senhas antes de iniciar containers, aguarda os healthchecks e mantém volumes existentes. Se alterar a senha no painel, atualize também o .env para as futuras execuções do script. As variáveis de senha dos containers são apenas de inicialização, não redefinem contas existentes.

| Serviço | Acesso inicial |
| --- | --- |
| Technitium | http://192.168.15.30:15380 (usuário admin, DNS_PASSWORD) |
| Nginx Proxy Manager | http://192.168.15.30:81 (NPM_EMAIL, NPM_PASSWORD) |
| DNS | 192.168.15.30:53 TCP/UDP |
| Proxy | 80 e 443 |

Consulte as credenciais no .env local; não publique nem compartilhe esse arquivo. Os painéis usam HTTP inicialmente: acesse somente de uma rede confiável. Se a conta inicial do NPM não estiver disponível, conclua o assistente inicial do painel conforme a versão instalada.

## Criar um domínio

O DNS cria automaticamente dns.home.arpa e *.home.arpa apontando para o IP da LAN. Subdomínios resolvem para o proxy, mas cada serviço HTTP precisa de seu próprio Proxy Host.

Em Nginx Proxy Manager, vá em Hosts > Proxy Hosts > Add Proxy Host, informe o domínio, scheme, IP e porta do backend, ative Websockets Support quando necessário e salve.

| Domínio | Scheme | Forward IP | Porta de exemplo |
| --- | --- | --- | --- |
| jellyfin.home.arpa | http | 192.168.15.30 | 8096 |
| sonarr.home.arpa | http | 192.168.15.30 | 8989 |
| radarr.home.arpa | http | 192.168.15.30 | 7878 |
| prowlarr.home.arpa | http | 192.168.15.30 | 9696 |
| seerr.home.arpa | http | 192.168.15.30 | 5055 |
| deluge.home.arpa | http | 192.168.15.30 | 8112 |
| technitium.home.arpa | http | dns | 5380 |

Confirme as portas reais com docker ps. O DNS e o proxy compartilham uma rede Docker; para outros containers, use o IP do host com porta publicada ou conecte os containers a uma rede compartilhada e use seus nomes de serviço. Não use localhost como backend: dentro do proxy ele aponta para o próprio container.

## Ativar na LAN

1. Teste o DNS diretamente antes de mexer no roteador:
   ```bash
   dig @192.168.15.30 jellyfin.home.arpa A +short
   dig @192.168.15.30 jellyfin.home.arpa A +tcp +short
   dig @192.168.15.30 example.org A
   curl --resolve jellyfin.home.arpa:80:192.168.15.30 http://jellyfin.home.arpa/
   ```
2. Configure o DHCP do roteador para distribuir 192.168.15.30 como DNS. Se não houver essa opção, configure manualmente o DNS dos clientes. Renove o DHCP/reconecte o Wi-Fi.
3. Não use um DNS público como secundário se precisar de resolução local confiável. Verifique também o DNS distribuído via IPv6 e DNS seguro/DoH do navegador; eles podem contornar o DNS local.
4. Teste com getent hosts jellyfin.home.arpa no Linux ou nslookup jellyfin.home.arpa no Windows.

A stack não altera automaticamente o DHCP do roteador. Não ative outro DHCP sem desativar o anterior e planejar a migração. Para evitar indisponibilidade se o servidor cair, use um segundo resolvedor local com a mesma zona; em emergência, restaure o DNS anterior nos clientes/roteador.

## Operação

```bash
docker compose ps
docker compose logs -f dns proxy
python3 scripts/setup.py --dns-only
docker compose config --quiet
python3 -m unittest discover -s tests
```

O script não sobrescreve registros DNS conflitantes nos nomes gerenciados (A, AAAA, CNAME, DNAME, NS, APP e ANAME). Para adicionar uma exceção ao wildcard, crie um registro A específico na zona. Se a porta 53 estiver ocupada, identifique o processo com ss; não desative o resolvedor do sistema sem planejar sua substituição. Um conflito na 80/443 indica outro proxy/webserver ativo.

Para atualizar, faça backup e revise as tags no .env e as notas de release, depois execute docker compose pull e docker compose up -d. Os volumes persistem ao executar docker compose down. Nunca use down -v sem intenção explícita de apagar os dados.

### Backup

Pare a stack com docker compose stop para obter cópia consistente. Faça backup dos três volumes nomeados (dns_config, proxy_data, proxy_certs; prefixo homelab-network-stack_) e do .env por meio de ferramenta de backup Docker. Guarde as cópias criptografadas, pois contêm credenciais e chaves. Reinicie com docker compose start. Teste a restauração antes de alterar a infraestrutura.

### Segurança e HTTPS

Não encaminhe portas do roteador para esta stack, especialmente DNS e painéis administrativos. Limite o acesso à LAN confiável via firewall (considere as regras Docker/DOCKER-USER e teste de outro segmento). A recursão é limitada a redes privadas, mas isso não substitui o firewall. O bind usa somente o IPv4 informado. Isso não é uma ACL: redes roteadas podem alcançá-lo. As credenciais estão no .env e no ambiente dos containers, acessíveis a administradores Docker. O provisionamento usa HTTP local, sem proxies de ambiente ou redirecionamentos. Configure HTTPS privado e restrinja os painéis antes de usá-los em redes não confiáveis.

Para HTTPS em home.arpa, use certificado de uma CA privada confiável nos clientes e importe no NPM. Let's Encrypt não emite certificados para home.arpa. Não desabilite a verificação TLS. DHCP, bloqueio por listas e CA local são configurações opcionais, não ativadas automaticamente.

## Referências

- https://github.com/TechnitiumSoftware/DnsServer/blob/master/docker-compose.yml
- https://github.com/TechnitiumSoftware/DnsServer/blob/master/APIDOCS.md
- https://nginxproxymanager.com/setup/
- https://www.rfc-editor.org/rfc/rfc8375

## CI

O workflow valida a configuração, roda testes unitários e instala a stack descartável em um runner Linux. Verifica autenticação no DNS, resolução UDP/TCP e reaplicação idempotente. O teste não altera o DHCP nem usa a rede doméstica. O runner destrói apenas os volumes descartáveis criados pelo CI.
