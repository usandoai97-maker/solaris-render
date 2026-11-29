# Solaris Coin — Cliente

Programa de mesa em Python para o cliente, sem navegador e sem `localhost`. Interface clara e simples, no estilo padrão do Windows. Cada dispositivo tem uma carteira SLS própria; uma senha de 24 dígitos recupera a mesma carteira em outro aparelho.

## Abrir

**`ClienteGUI\SolarisClienteGUI.exe`** — duplo clique, sem console e sem precisar de Python. É o entregável principal.

Também dá para rodar do código com duplo clique em **`Iniciar Cliente GUI.bat`**, que exige Python instalado.

Para uma máquina sem Python e sem querer baixar o `.exe`, use **`Instalar e Abrir Cliente.bat`**: ele verifica se existe Python, baixa e instala o Python 3.12 se não houver, instala as dependências e abre o aplicativo. Funciona com as pastas `solaris-coin` e `solaris-clientes` lado a lado, como vêm no `solaris-render.zip`.

Os dados ficam em `ClienteGUI\data\`: carteira, cadeia, mercado, dispositivo, senha de recuperação e `.env`.

## Servidor público sem login e sem roteador

A pasta `tunel\` contém o `cloudflared.exe`. Ele abre um túnel de saída: o PC conecta para fora e recebe um endereço público. Não pede conta, não abre porta no roteador e não depende de DNS.

Endereço ativo agora, testado de fora:

```
https://pride-desired-glucose-laboratory.trycloudflare.com
```

O endereço fica em `tunel\url.txt`. Para abrir de novo: duplo clique em **`tunel\iniciar.bat`** — ele sobe o portal se ele não estiver ativo e grava a nova URL. Para encerrar: `tunel\parar.bat`.

A URL é temporária: muda cada vez que o túnel é reiniciado. Não é fixa como o DuckDNS.

## Alternativa com DuckDNS e IPv6

Sem túnel, o portal escuta em IPv6 (`HOST=::`) e o DuckDNS aponta o nome para o IPv6 do PC:

```
http://ddsuperdd.duckdns.org:8765
```

- IPv6 do PC: `2804:7f3:41a:8965:8918:b401:6426:be1a`
- `rede\atualizar_duckdns.ps1` atualiza A e AAAA a cada 5 minutos
- Agendar: `rede\instalar.ps1` como Administrador

Limite comum às duas opções: o PC precisa estar ligado. Nenhuma delas funciona com todos os aparelhos desligados.

## O que a janela tem

- **Minha carteira:** saldo, endereço com botão copiar e ID do dispositivo
- **Recuperação:** gerar senha de 24 dígitos e entrar com a senha gerada em outro aparelho
- **Comprar SLS:** mínimo de R$ 0,01 no valor total; preço inicial de R$ 0,0001 por SLS; cada compra soma R$ 0,0001 ao preço, aplicado uma vez por hora para todos; **QR Pix ou cartão de crédito**
- **Ofertas:** criar oferta com chave Pix pelo preço atual ou com desconto; ver ofertas abertas e comprar
- **Trocas:** liquidar troca — SLS transferidos na cadeia e Pix registrado com valor líquido
- **Compras:** histórico com botão para rever o QR

Tudo roda em segundo plano; a janela não trava durante a criação da cobrança.

## Regras do preço e da liberação

- O preço inicial é R$ 0,0001 por SLS.
- Cada compra acrescenta R$ 0,0001 ao preço. Os acréscimos são acumulados e aplicados no início da hora seguinte, valendo para todos os clientes — uma compra em qualquer ponto do país altera o preço visto em outro ponto.
- A compra mínima é o que equivale a R$ 0,01 no preço vigente.
- Compra não tem cobrança. A venda tem a taxa configurada, exceto abaixo de R$ 1,00.
- No início, 2.000 SLS estão liberados. Após a primeira compra, libera-se mais 2.000 SLS a cada semana, até completar os 20.000.000 do genesis.

## Pagamento Pix direto ao vendedor

Nas trocas P2P o dinheiro **não passa por provedor nem por banco**: o programa gera um BR Code Pix válido (EMV) com a chave do vendedor e o valor total da compra. O comprador escaneia e paga direto na chave dele.

- O valor do QR já inclui a taxa de 1% embutida (comprador paga valor + taxa; vendedor recebe esse total)
- O tipo da chave é detectado entre `EMAIL`, `CPF`, `CNPJ`, `PHONE` e `PIX_CODE`
- O QR da troca abre na hora em **Pagar oferta (abrir QR)** e pode ser revisto na aba Trocas
- Como o pagamento acontece fora do app, o vendedor confirma o recebimento com **Confirmar pagamento recebido** — só então os SLS são transferidos na cadeia

A compra de SLS do tesouro continua usando Mercado Pago (Pix ou cartão). O webhook `/webhook/mercadopago` confirma essas compras; trocas P2P não dependem dele.

As chaves Ed25519 em `chaves/` e as variáveis `MP_PRIVATE_KEY_PATH`, `MP_TEST_TOKEN` e `MP_ENFORCE_SIGNATURE` ficaram para uma eventual habilitação de Payouts, mas **não são mais necessárias** para a troca entre pessoas.

## Recuperação

1. No aparelho atual, clicar em **Gerar senha de 24 dígitos** e guardar os dígitos
2. No aparelho novo, abrir o programa, preencher os 24 dígitos e clicar em **Entrar**
3. A mesma carteira é vinculada ao novo dispositivo

Gerar outra senha invalida a anterior. O código é salvo como hash SHA-256.

## Token do Mercado Pago

O QR de pagamento depende do link de cobrança. O token não vai dentro do `.exe`: ele fica em `ClienteGUI\data\.env`:

```
MERCADO_LIVRE_TOKEN=APP_USR-...
```

Não é obrigatório informar e-mail ou CPF do pagador. Sem eles o QR é gerado normalmente; o Mercado Pago pode recusar a cobrança com `rejected_high_risk`, mas isso não impede o programa de funcionar.

Sem token, o programa avisa que não há QR de pagamento. `data/` está no `.gitignore`.

## Proteções do portal

- sessões assinadas com HMAC e cookies `HttpOnly`/`SameSite`
- token CSRF em todo formulário
- limite de requisições por IP e teto de 16 KB por corpo
- cabeçalhos `nosniff`, `X-Frame-Options: DENY`, CSP e `Referrer-Policy`
- chaves privadas nunca saem do servidor
- atrás do nginx, com HTTPS via certbot

## Publicar no Render (grátis, sem CNPJ)

1. Crie conta pessoal em https://render.com/ (pode entrar com Google ou GitHub)
2. Envie um repositório com as pastas `solaris-coin` e `solaris-clientes` na raiz
3. **New → Web Service** → selecione o repositório; o `render.yaml` é detectado automaticamente
4. No painel, preencha apenas `MERCADO_LIVRE_TOKEN`
5. Deploy. A URL será `https://solaris-clientes.onrender.com`

A página inicial do site é **distribuidora do cliente**, não uma versão web: o visitante clica em **Baixar cliente (.zip com .bat)** em `/download/solaris-cliente.zip`, descompacta mantendo `solaris-coin` e `solaris-clientes` lado a lado e roda `Instalar e Abrir Cliente.bat`. Não há mais `.exe` no site. As rotas do portal continuam existindo em `/entrar`, mas não são o foco.

O `render.yaml` já define `HOST=0.0.0.0`, health check em `/health` e `SOLARIS_DATA_DIR=/tmp/solaris-data`. O disco do plano free é temporário: quando o serviço dorme ou reinicia, contas e cadeia voltam ao estado inicial. O serviço também dorme após inatividade e acorda na primeira visita.

## Gambiarra sem hospedagem

`gambiarra/instalar.bat` registra tarefas para o PC acordar sozinho às 08:00 e subir o portal no login, com um vigilante que reinicia o processo se ele cair. Veja `gambiarra/README.md` para DNS dinâmico e encaminhamento de porta. Sem nenhum aparelho ligado, nada responde — a gambiarra faz o PC ligar e servir por você.

## Iniciador remoto de um clique

`Iniciar Servidor Remoto.bat` roda `remote_start.py`. Copie `deploy/launcher.example.json` para `deploy/launcher.json` e escolha `ssh` (reinicia o serviço na VM) ou `hook` (dispara deploy no Render). Ele ainda consulta `health_url` para confirmar que o servidor está no ar. O PC pode estar desligado: quem executa é o host remoto.

## Reset geral

`python reset_all.py --yes` devolve os 20.000.000 SLS ao genesis em todas as cadeias locais, limpa ofertas, trocas e compras, e aponta o preço inicial. As contas por dispositivo são preservadas, mas ficam sem saldo.

## Testes

```powershell
python -m unittest discover -s tests -v
```

Webhook do Mercado Pago pendurado até o site estar no ar.
