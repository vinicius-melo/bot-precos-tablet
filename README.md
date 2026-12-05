# 🤖 Bot de preços — Galaxy Tab S10

Robô que verifica **de hora em hora** os preços do Galaxy Tab S10 FE, S10 FE+ e S10 Lite,
cruza com os **cupons ativos** das lojas e te avisa no **WhatsApp** quando algum fica abaixo do preço que você quer pagar.

## Como funciona

- **Preços:** vêm do [Zoom](https://www.zoom.com.br), que junta ofertas de Amazon, Magalu, KaBuM!, Casas Bahia e outras lojas.
- **Cupons:** também vêm do Zoom, que confere os cupons nas lojas automaticamente. O bot usa só os cupons **ativos e dentro da validade**.
  - Cupom ligado ao **próprio tablet** (verificado nele): entra no cálculo do preço final.
  - Cupom que **exige cartão ou conta de um banco** (ex.: PORTO15OFF = Porto Bank): aparece separado, com aviso, e não conta para o alvo.
  - Outros cupons da loja: aparecem só como dica ("teste no carrinho").
- **Quando avisa:** quando o melhor preço (com cupom válido) fica **igual ou abaixo do alvo**.
  - Não repete o mesmo aviso por 24 h, a não ser que o preço caia mais R$ 30.
  - Todo dia às 20h manda um **resumo** com o melhor preço de cada modelo, para você saber que o bot está vivo.

| Modelo | Preço-alvo |
|---|---|
| Tab S10 FE+ 13" (Wi-Fi e 5G) | R$ 2.500 |
| Tab S10 FE 10,9" | R$ 2.300 |
| Tab S10 Lite 128 GB | R$ 2.000 |
| Tab S10 Lite 256 GB | R$ 2.100 |

---

## Configuração (uns 10 minutos, uma vez só)

### 1. Pegar sua chave do WhatsApp (CallMeBot, grátis)
1. Abra <https://www.callmebot.com/blog/free-api-whatsapp-messages/>.
2. Salve nos seus contatos o número de WhatsApp que aparece na página.
3. Mande para esse contato a mensagem que a página indica (`I allow callmebot to send me messages`).
4. Você recebe de volta uma **apikey** (um número). Guarde-a.

> O CallMeBot só manda mensagens para o **seu próprio número**, e é feito para avisos pessoais como este.

### 2. Colocar os arquivos no GitHub
Crie um repositório **privado** (ex.: `bot-precos-tablet`) com os arquivos desta pasta.

### 3. Cadastrar os segredos
No repositório: **Settings → Secrets and variables → Actions → New repository secret**. Crie:

| Nome | Valor |
|---|---|
| `CALLMEBOT_PHONE` | seu número com país e DDD, ex.: `+5511999998888` |
| `CALLMEBOT_APIKEY` | a apikey que você recebeu |

*(Opcional, Telegram)* `TELEGRAM_BOT_TOKEN` e `TELEGRAM_CHAT_ID`. Se configurar os dois canais, recebe nos dois.

### 4. Testar
**Actions → Monitor de preços → Run workflow →** modo `teste` → **Run workflow**.
Em até 1 minuto deve chegar um "✅ Teste do bot de preços" no WhatsApp.
Depois rode com o modo `resumo` para ver os preços atuais.

Pronto. A partir daí ele roda sozinho de hora em hora.

---

## Ajustes (direto no navegador)
Abra `config.json` no GitHub, clique no lápis ✏️, altere e salve (**Commit changes**):

- `preco_alvo`: o preço que você quer pagar.
- `cupons_de_banco_que_posso_usar`: se você tem o cartão, coloque o começo do código para o cupom contar no preço. Ex.: `["PORTO"]` para Porto Bank.
- `resumo_diario`: `false` desliga o resumo das 20h. `hora_resumo_diario` muda o horário.
- Para remover um modelo, apague o bloco dele em `produtos`.

## Onde ver o que o bot fez
Em **Actions**, clique em qualquer execução. Aparece uma tabela com o melhor preço, a loja e o cupom de cada modelo.

## Limitações (importante)
- O bot só enxerga as lojas que o Zoom acompanha. Ofertas relâmpago do app de uma loja, ou cupons divulgados só em redes sociais, podem escapar.
- Os cupons são conferidos pelo Zoom, mas o preço final é sempre o que aparece **no carrinho da loja**.
- O link do alerta abre a oferta no Zoom, que leva para a loja.
- Se o Zoom mudar o site, o bot pode parar de funcionar. O GitHub te manda um e-mail quando uma execução falha.
- O GitHub pausa tarefas agendadas de repositórios parados há 60 dias. O resumo diário salva o estado e mantém o repositório ativo.
- Repositório privado: o plano grátis do GitHub dá 2.000 minutos/mês de Actions. O bot usa uns 750, então sobra bastante.

## Rodar no computador (opcional)
```bash
python monitor.py --dry-run --resumo   # mostra o que mandaria, sem enviar nada
```
