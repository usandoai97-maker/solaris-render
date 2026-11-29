# Solaris Coin (SLS)

Blockchain própria, implementada do zero em Python puro. Sem dependências externas, sem deploy, sem publicação — protótipo local.

## Regras econômicas

- **Genesis:** 20.000.000 SLS
- **Toda semana:** release aleatório de 2.000 a 5.000 SLS, sorteado de forma determinística a partir do hash do bloco anterior e da semana ISO. Só o primeiro bloco de cada semana emite; os demais têm recompensa zero.
- **Compra:** o sistema gera uma cobrança no Mercado Pago com o token configurado.
- **Troca P2P:** o comprador paga o valor com acréscimo configurado; o vendedor cadastra a chave Pix e recebe o valor líquido.

## O que já funciona

- Emissão semanal verificável por qualquer nó
- Modelo UTXO com assinatura ECDSA secp256k1 implementada à mão
- Endereços Base58Check, raiz Merkle, proof-of-work para selar blocos
- Persistência atômica da cadeia e do mercado
- Nó HTTP com compras, ofertas, aceite, liquidação e webhook
- GUI desktop com abas **Blocos** e **Mercado**

## Estrutura

```
solaris-coin/
├── config.py                 # reexporta src/config.py
├── solaris_gui.pyw           # inicia a GUI sem console
├── Iniciar Solaris Coin.bat  # duplo clique
├── src/
│   ├── gui.py                # interface desktop
│   ├── market.py             # compras, ofertas, trocas, Pix e taxa
│   ├── blockchain.py         # cadeia, emissão semanal, validação
│   ├── node.py               # nó HTTP
│   ├── config.py             # parâmetros da rede
│   ├── crypto.py / wallet.py / transaction.py / block.py / cli.py
├── tests/                    # 20 testes
└── data/                     # cadeia, carteira, mercado e .env (ignorado pelo git)
```

## Como colocar o token do Mercado Livre corretamente

1. Abra a pasta `data/` dentro de `C:\Users\ADMIN\Desktop\solaris-coin`. Crie a pasta se ela não existir.
2. Crie um arquivo chamado **`.env`** (começa com ponto, sem extensão).
3. Coloque exatamente uma linha, sem aspas e sem espaços ao redor do `=`:

```
MERCADO_LIVRE_TOKEN=APP_USR-xxxxxxxxxxxx
```

4. Salve e reinicie a GUI. No topo da aba **Mercado** aparece "Token Mercado Livre: configurado".
5. Se quiser receber os webhooks de pagamento publicamente, ajuste `MP_NOTIFICATION_URL` em `src/config.py` para a URL do seu domínio, por exemplo `https://seu-dominio.com/webhook/mercadopago`.

Alternativa sem arquivo: variável de ambiente do Windows.

```powershell
setx MERCADO_LIVRE_TOKEN "APP_USR-xxxxxxxxxxxx"
```

Depois feche e abra o terminal/GUI de novo para a variável valer.

`data/` e `.env` estão no `.gitignore`. O token nunca entra no código nem no repositório.

Sem token, o sistema continua funcionando localmente: pedidos e ofertas ficam com status `sem_token`, com todos os valores calculados. É só ligar o token quando você quiser gerar cobranças reais.

## Interface gráfica

Duplo clique em **`Iniciar Solaris Coin.bat`**. A janela não abre console.

- **Carteira:** saldo, suprimento, endereço com copiar
- **Ações:** atualizar e controlar o nó HTTP (sem botão de minerar)
- **Enviar:** transferência confirmada automaticamente
- **Aba Blocos:** cadeia, mempool, semana atual e próximo release
- **Aba Mercado:** comprar SLS, criar oferta com Pix, comprar oferta, liquidar troca

Na liquidação, o sistema registra a instrução de pagamento com chave Pix, valor bruto e valor líquido. O envio do Pix em si depende de integração com PSP/banco — o que está implementado é o cálculo, o registro e a confirmação on-chain da transferência de SLS.

## Nó HTTP

```powershell
python src/cli.py node --port 8545
```

| Método | Rota | Função |
|---|---|---|
| GET | `/info` | estado, semana e próximo release |
| GET | `/chain` | cadeia completa |
| GET | `/market` | pedidos, ofertas e trocas |
| GET | `/balance/<endereco>` | saldo |
| POST | `/tx` | envia e confirma transação |
| POST | `/market/purchase` | `{"address","amount","price"}` |
| POST | `/market/offer` | `{"pix_key","amount","price"}` |
| POST | `/market/accept` | `{"offer_id","address"}` |
| POST | `/market/settle` | `{"trade_id","payment_id"}` |
| POST | `/market/webhook` | notificação do Mercado Pago |
| POST | `/chain` | sincronização entre nós |

## Constantes

- 1 SLS = 100.000.000 sats
- Release semanal: 2.000 a 5.000 SLS
- Taxa P2P: configurada em `MARKET_FEE_RATE`
- Difficulty: 3 zeros hexadecimais

## Estado atual

Cadeia local com o genesis de 20M, emissão semanal ativa e mercado sem token configurado. Nada publicado. Testes: `python -m unittest discover -s tests -v` (20 testes).
