# 🤖 Bot de preços — Galaxy Tab S10

Robô que verifica **a cada 30 minutos** os preços do Galaxy Tab S10 FE, S10 FE+ e S10 Lite,
cruza com os **cupons ativos** das lojas e te avisa no **Telegram** (ou WhatsApp) quando algum fica abaixo do preço que você quer pagar.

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

### 1. Criar o seu bot no Telegram (grátis, 2 minutos)
1. No Telegram, procure **@BotFather** (tem o selo azul de verificado) e toque em **Iniciar**.
2. Mande `/newbot`.
3. Escolha um nome (ex.: `Preços Tablet`) e depois um usuário terminado em `bot` (ex.: `precos_tablet_vini_bot`).
4. O BotFather responde com um **token**, parecido com `123456789:AAH...`. Copie esse token.
   > O token é a "senha" do bot: não mande para ninguém nem cole em chats.
5. Abra o link do seu bot (o BotFather manda um `t.me/...`) e toque em **Iniciar**. Sem isso, o bot não pode falar com você.

### 2. Colocar os arquivos no GitHub
Envie os arquivos desta pasta para o repositório **privado** `bot-precos-tablet`.

### 3. Cadastrar o segredo
No repositório: **Settings → Secrets and variables → Actions → New repository secret**:

| Nome | Valor |
|---|---|
| `TELEGRAM_BOT_TOKEN` | o token que o BotFather te deu |

Não precisa do ID do chat: na primeira execução, o bot acha a sua conversa e guarda.

*(Opcional, WhatsApp pelo CallMeBot, quando tiver vaga)* `CALLMEBOT_PHONE` (ex.: `+5511999998888`) e `CALLMEBOT_APIKEY`.
Passo a passo em <https://www.callmebot.com/blog/free-api-whatsapp-messages/>. Se configurar os dois canais, recebe nos dois.

### 4. Testar
**Actions → Monitor de preços → Run workflow →** modo `teste` → **Run workflow**.
Em até 1 minuto deve chegar "✅ Teste do bot de preços" no Telegram.
Se não chegar, confira se você tocou em **Iniciar** no seu bot e rode o teste de novo.
Depois rode com o modo `resumo` para ver os preços atuais, ou `exemplo` para ver como chega um alerta (com o botão de compra).

Pronto. A partir daí ele roda sozinho.

### 5. Disparo a cada 30 min (cron-job.org)
O agendamento do próprio GitHub atrasa e pula horários, então ele fica só como reserva (a cada 3 h).
Quem dispara o bot a cada 30 min é o [cron-job.org](https://cron-job.org):
- **URL:** `https://api.github.com/repos/vinicius-melo/bot-precos-tablet/actions/workflows/monitor.yml/dispatches`
- **Método:** `POST` · **Corpo:** `{"ref":"main"}`
- **Cabeçalhos:** `Accept: application/vnd.github+json`, `Authorization: Bearer <chave github_pat_...>`,
  `X-GitHub-Api-Version: 2022-11-28`, `Content-Type: application/json`
- A chave é um *fine-grained token* do GitHub com acesso só a este repositório e permissão **Actions: Read and write**.
  Quando ela vencer, gere outra igual e troque no cron-job.org (o teste deve dar **204 No Content**).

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
- O botão **🛒 Comprar** do alerta usa o mesmo link do botão "Ir à loja" do Zoom: abre o produto direto na loja, pronto para pôr no carrinho.
- Se o Zoom mudar o site, o bot pode parar de funcionar. O GitHub te manda um e-mail quando uma execução falha.
- O GitHub pausa tarefas agendadas de repositórios parados há 60 dias. O resumo diário salva o estado e mantém o repositório ativo.
- Repositório privado: o plano grátis do GitHub dá 2.000 minutos/mês de Actions. Verificando a cada 30 min, o bot usa uns 1.500.

## Rodar no computador (opcional)
```bash
python monitor.py --dry-run --resumo   # mostra o que mandaria, sem enviar nada
```
