#!/usr/bin/env python3
"""Bot de preços: acompanha tablets no Zoom, cruza com cupons ativos e avisa no WhatsApp.

Uso:
  python monitor.py              # execução normal (envia alertas e salva estado)
  python monitor.py --dry-run    # só mostra o que faria, sem enviar nem salvar
  python monitor.py --teste      # envia uma mensagem de teste para conferir o WhatsApp/Telegram
  python monitor.py --resumo     # força o envio do resumo diário agora
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo

    TZ = ZoneInfo("America/Sao_Paulo")
except Exception:  # sem base de fusos no sistema
    TZ = timezone(timedelta(hours=-3))

BASE = "https://www.zoom.com.br"
USER_AGENT = "Mozilla/5.0 (compatible; precobot-pessoal/1.0; monitor de precos de uso pessoal)"
PASTA = Path(__file__).resolve().parent
ARQ_CONFIG = PASTA / "config.json"
ARQ_ESTADO = PASTA / "estado.json"
PAUSA_ENTRE_PEDIDOS = 2  # segundos, para não sobrecarregar o site

# cupons que costumam exigir cartão/conta de um banco específico
CUPOM_DE_BANCO = re.compile(
    r"^(PORTO|NUBANK|NUPAY|INTER|ITAU|BRADESCO|SANTANDER|C6|PICPAY|MERCADOPAGO|MPAGO|CAIXA|"
    r"ELO|VISA|MASTER|AMEX|XP|BTG|NEON|SICREDI|SICOOB|BB|PAN|WILL|BANCO|CARTAO)",
    re.I,
)

PALAVRAS_EXCLUIR = re.compile(
    r"usad|recondicionad|seminov|vitrine|mostru[aá]rio|open ?box|reembalad|outlet|defeito",
    re.I,
)


# --------------------------------------------------------------------------- util
def agora():
    return datetime.now(TZ)


def reais(v):
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def baixar(url, tentativas=3):
    ultimo_erro = None
    for i in range(tentativas):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": USER_AGENT, "Accept-Language": "pt-BR,pt;q=0.9"},
            )
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            ultimo_erro = e
            time.sleep(5 * (i + 1))
    raise RuntimeError(f"falha ao baixar {url}: {ultimo_erro}")


def data_iso(s):
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%f%z")
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(s)
        except (TypeError, ValueError):
            return None


# ------------------------------------------------------------------ leitura Zoom
def ler_produto(html, url_pagina):
    """Extrai ofertas, histórico e códigos Amazon (ASIN) da página de produto do Zoom."""
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise ValueError("página sem __NEXT_DATA__ (o Zoom pode ter mudado o layout)")
    dados = json.loads(m.group(1))
    st = dados.get("props", {}).get("initialReduxState", {})
    bloco = st.get("offers", {}) or {}

    brutas = []
    if bloco.get("bestOffer"):
        brutas.append(bloco["bestOffer"])
    brutas += bloco.get("offerList") or []

    ofertas, vistos = [], set()
    for o in brutas:
        oid = str(o.get("id"))
        if oid in vistos or not o.get("price"):
            continue
        vistos.add(oid)
        titulo = o.get("name") or ""
        if PALAVRAS_EXCLUIR.search(titulo):
            continue
        ofertas.append(
            {
                "id": oid,
                "loja": o.get("sellerName") or "?",
                "loja_id": str(o.get("merchantId") or o.get("sellerID") or ""),
                "marketplace": bool(o.get("sellerIsMarketplace")),
                "preco": float(o["price"]),
                "parcelas": int(o.get("numParcels") or 0),
                "valor_parcela": float(o.get("parcelValue") or 0),
                "titulo": titulo,
                "link": f"{url_pagina}?highlightedItemId={oid}",
                # mesmo link do botão "Ir à loja" do Zoom: abre o produto direto no site da loja
                "link_compra": f"{BASE}/lead?oid={oid}&channel=1",
            }
        )
    ofertas.sort(key=lambda x: x["preco"])

    # histórico de preços (~40 dias) que o próprio Zoom publica
    hist = []
    for dias in (st.get("priceHistory", {}).get("priceHistory") or {}).values():
        for d in dias.get("days") or []:
            if d.get("price"):
                hist.append((float(d["price"]), d.get("date")))
    menor_hist = min(hist) if hist else None

    asins = set(re.findall(r"amazon\.com\.br/(?:[^\"'\s]*/)?(?:dp|product-reviews|gp/product)/(B0[A-Z0-9]{8})", html))
    return {"ofertas": ofertas, "menor_historico": menor_hist, "asins": asins, "total_ofertas": bloco.get("countOfOffers")}


def ler_cupons(html):
    """Lista de cupons ativos da página de cupons de uma loja no Zoom."""
    pedacos = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', html, re.S)
    texto = "".join(json.loads('"' + p + '"') for p in pedacos)
    i = texto.find('"promotions":[')
    if i < 0:
        return []
    lista, _ = json.JSONDecoder().raw_decode(texto, i + len('"promotions":'))
    agora_ = agora()
    cupons, codigos = [], set()
    for p in lista:
        codigo = (p.get("code") or "").strip()
        if not codigo or p.get("status") != "ACTIVE" or p.get("coupon_type") != "DISCOUNT":
            continue
        ini, fim = data_iso(p.get("start_date")), data_iso(p.get("expiration_date"))
        if (ini and ini > agora_) or (fim and fim < agora_):
            continue
        chave = (codigo, p.get("deep_link_url"))
        if chave in codigos:
            continue
        codigos.add(chave)
        cupons.append(
            {
                "codigo": codigo,
                "tipo": p.get("discount_type"),
                "valor": float(p.get("value") or 0),
                "loja_id": str(p.get("merchant_id") or ""),
                "link": (p.get("deep_link_url") or "").lower(),
                "descricao": p.get("description") or "",
                "validade": fim,
            }
        )
    return cupons


def preco_com_cupom(preco, cupom):
    if cupom["tipo"] == "PERCENTAGE_DISCOUNT" and 0 < cupom["valor"] < 60:
        return round(preco * (1 - cupom["valor"] / 100), 2)
    if cupom["tipo"] == "VALUE_DISCOUNT" and 0 < cupom["valor"] < preco * 0.5:
        return round(preco - cupom["valor"], 2)
    return None


def desc_cupom(c):
    if c["tipo"] == "PERCENTAGE_DISCOUNT":
        return f"{c['codigo']} ({c['valor']:g}%)"
    return f"{c['codigo']} ({reais(c['valor'])})"


def e_cupom_de_banco(cupom):
    return bool(CUPOM_DE_BANCO.search(cupom["codigo"])) or "cartão" in cupom["descricao"].lower()


def cupom_e_do_produto(cupom, produto, asins):
    link = cupom["link"]
    if any(a.lower() in link for a in asins):
        return True
    return any(p.lower() in link for p in produto.get("palavras_cupom", []))


# --------------------------------------------------------------------- análise
def analisar(config, log=print):
    cache_cupons = {}
    bancos_ok = [b.upper() for b in config["ajustes"].get("cupons_de_banco_que_posso_usar", [])]
    resultados = []
    for prod in config["produtos"]:
        url = BASE + prod["zoom"]
        r = {"produto": prod, "url": url, "erro": None}
        try:
            info = ler_produto(baixar(url), url)
        except Exception as e:
            r["erro"] = str(e)
            log(f"[erro] {prod['nome']}: {e}")
            resultados.append(r)
            time.sleep(PAUSA_ENTRE_PEDIDOS)
            continue
        time.sleep(PAUSA_ENTRE_PEDIDOS)

        alvo = prod["preco_alvo"]
        ofertas = [o for o in info["ofertas"] if o["preco"] >= alvo * 0.4]  # descarta anúncios estranhos
        # cupons das lojas das 4 ofertas mais baratas
        lojas = []
        for o in ofertas:
            if o["loja_id"] and o["loja_id"] not in lojas:
                lojas.append(o["loja_id"])
        for loja_id in lojas[:4]:
            if loja_id not in cache_cupons:
                try:
                    cache_cupons[loja_id] = ler_cupons(baixar(f"{BASE}/cupom-de-desconto/loja-{loja_id}"))
                except Exception as e:
                    log(f"[aviso] cupons da loja {loja_id}: {e}")
                    cache_cupons[loja_id] = []
                time.sleep(PAUSA_ENTRE_PEDIDOS)

        melhor = None
        for o in ofertas:
            cupons_loja = cache_cupons.get(o["loja_id"], [])
            o["cupom"], o["preco_final"] = None, o["preco"]
            o["cupom_banco"], o["preco_banco"] = None, None
            for c in cupons_loja:
                if not cupom_e_do_produto(c, prod, info["asins"]):
                    continue
                p = preco_com_cupom(o["preco"], c)
                if not p:
                    continue
                de_banco = e_cupom_de_banco(c)
                if de_banco and not any(c["codigo"].upper().startswith(b) for b in bancos_ok):
                    if o["preco_banco"] is None or p < o["preco_banco"]:
                        o["cupom_banco"], o["preco_banco"] = c, p
                elif p < o["preco_final"]:
                    o["cupom"], o["preco_final"] = c, p
            usados = {x["codigo"] for x in (o["cupom"], o["cupom_banco"]) if x}
            o["outros_cupons"] = []
            for c in cupons_loja:
                if c["codigo"] not in usados:
                    usados.add(c["codigo"])
                    o["outros_cupons"].append(c)
            if melhor is None or o["preco_final"] < melhor["preco_final"]:
                melhor = o

        r.update(
            {
                "ofertas": ofertas,
                "melhor": melhor,
                "menor_historico": info["menor_historico"],
                "total_ofertas": info["total_ofertas"],
            }
        )
        resultados.append(r)
    return resultados


# -------------------------------------------------------------------- mensagens
def apelido(produto):
    return produto["nome"].replace("Galaxy Tab ", "")


def reais_curto(v):
    """R$ 2.249 (sem centavos), para listas."""
    return reais(round(v)).replace(",00", "")


def linha_historico(r, preco):
    if not r.get("menor_historico"):
        return None
    v, d = r["menor_historico"]
    data = f" ({d[8:10]}/{d[5:7]})" if d else ""
    if preco <= v:
        return "🏆 É o *menor preço dos últimos 40 dias*!"
    return f"📉 Menor preço dos últimos 40 dias: {reais_curto(v)}{data}"


def msg_alerta(r, max_cupons=0):
    p, m = r["produto"], r["melhor"]
    alvo, final = p["preco_alvo"], m["preco_final"]
    folga = alvo - final
    linhas = [
        "🟢 *PREÇO NO ALVO!*",
        f"📱 *{apelido(p)}*",
        "",
        f"💰 *{reais(final)}* na *{m['loja']}*" + (" (vendedor parceiro)" if m["marketplace"] else ""),
    ]
    if m["cupom"]:
        c = m["cupom"]
        ate = f", válido até {c['validade'].astimezone(TZ):%d/%m às %Hh%M}" if c["validade"] else ""
        linhas.append(f"🎟️ Preço já com o cupom *{c['codigo']}* (use no carrinho{ate}). Sem cupom: {reais(m['preco'])}")
    else:
        linhas.append("💳 Preço à vista (Pix/boleto)" + (f" · ou {m['parcelas']}x de {reais(m['valor_parcela'])}" if m["parcelas"] > 1 else ""))
    linhas.append(
        f"🎯 Seu alvo: {reais_curto(alvo)} → " + (f"*{reais(folga)} abaixo*" if folga >= 1 else "*exatamente no alvo*")
    )
    h = linha_historico(r, final)
    if h:
        linhas.append(h)
    if m.get("cupom_banco") and m["preco_banco"] < final:
        c = m["cupom_banco"]
        linhas.append(f"🏦 Se tiver o cartão do cupom *{c['codigo']}*, sai por {reais(m['preco_banco'])}")
    outros = [desc_cupom(c) for c in m.get("outros_cupons", [])][:max_cupons]
    if outros:
        linhas.append("🏷️ Outros cupons da loja para testar: " + ", ".join(outros))
    linhas += ["", "⚠️ Confira o valor no carrinho antes de pagar: ofertas acabam rápido."]
    return "\n".join(linhas)


def botoes_alerta(r):
    m = r["melhor"]
    return [(f"🛒 Comprar na {m['loja']} — {reais(m['preco_final'])}", m["link_compra"]), ("🔎 Comparar lojas", r["url"])]


def msg_resumo(resultados, estado=None):
    anteriores = (estado or {}).get("precos_resumo", {})
    linhas = [f"📊 *Resumo do dia — {agora():%d/%m}*", ""]
    ok = [r for r in resultados if r.get("melhor")]
    ok.sort(key=lambda r: r["melhor"]["preco_final"] / r["produto"]["preco_alvo"])
    for r in ok:
        p, m = r["produto"], r["melhor"]
        final, alvo = m["preco_final"], p["preco_alvo"]
        if final <= alvo:
            cor, status = "🟢", "no alvo!"
        else:
            cor = "🟡" if final <= alvo * 1.10 else "🔴"
            status = f"faltam {reais_curto(final - alvo)}"
        linhas.append(f"{cor} *{apelido(p)}*")
        detalhe = f"     {reais_curto(final)} na {m['loja']}" + (f" (cupom {m['cupom']['codigo']})" if m["cupom"] else "")
        linhas.append(f"{detalhe} · alvo {reais_curto(alvo)} · {status}")
        ant = anteriores.get(p["nome"])
        if ant and abs(final - ant) >= 1:
            seta = "⬇️ caiu" if final < ant else "⬆️ subiu"
            linhas.append(f"     {seta} {reais_curto(abs(final - ant))} desde o último resumo")
        linhas.append("")
    for r in resultados:
        if not r.get("melhor"):
            linhas += [f"⚪ *{apelido(r['produto'])}*", "     sem ofertas no momento", ""]
    linhas.append("🟢 no alvo · 🟡 até 10% acima · 🔴 mais de 10% acima")
    linhas.append("Quando algum ficar 🟢, você recebe um alerta na hora.")
    return "\n".join(linhas)


# ---------------------------------------------------------------------- envio
def para_html_telegram(texto):
    t = texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"\*([^*\n]+)\*", r"<b>\1</b>", t)


def telegram_api(token, metodo, dados=None):
    url = f"https://api.telegram.org/bot{token}/{metodo}"
    corpo = urllib.parse.urlencode(dados).encode() if dados else None
    try:
        with urllib.request.urlopen(url, data=corpo, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:  # a mensagem de erro nunca inclui o token
        try:
            return json.loads(e.read().decode())
        except Exception:
            return {"ok": False, "description": f"HTTP {e.code}"}
    except Exception as e:
        return {"ok": False, "description": type(e).__name__}


def chat_telegram(token, estado, log=print):
    """Usa TELEGRAM_CHAT_ID; se não houver, descobre pela última conversa com o bot e guarda no estado."""
    chat = os.getenv("TELEGRAM_CHAT_ID") or (estado or {}).get("telegram_chat_id")
    if chat:
        return chat
    resp = telegram_api(token, "getUpdates")
    if not resp.get("ok"):
        log(f"[telegram] o Telegram recusou o token ({resp.get('description')}): confira se cadastrou o token mais recente")
        return None
    atualizacoes = resp.get("result") or []
    for upd in reversed(atualizacoes):
        for tipo in ("message", "edited_message", "my_chat_member"):
            chat_info = (upd.get(tipo) or {}).get("chat") or {}
            if chat_info.get("type") == "private" and chat_info.get("id"):
                chat = str(chat_info["id"])
                if estado is not None:
                    estado["telegram_chat_id"] = chat
                log(f"[telegram] conversa encontrada ({chat_info.get('first_name', '')}) e salva")
                return chat
    eu = (telegram_api(token, "getMe").get("result") or {}).get("username")
    tipos = sorted({k for u in atualizacoes for k in u if k != "update_id"})
    hook = telegram_api(token, "getWebhookInfo").get("result") or {}
    if hook.get("url"):
        log(
            f"[telegram] o bot tem um webhook ativo ({urllib.parse.urlparse(hook['url']).hostname}), que recebe as "
            f"mensagens no lugar deste robô ({hook.get('pending_update_count', 0)} pendentes)"
        )
    log(
        f"[telegram] não achei sua conversa com @{eu} ({len(atualizacoes)} atualizações: {tipos or 'nenhuma'}). "
        f"Abra t.me/{eu}, toque em Iniciar (/start) e rode de novo"
    )
    return None


def enviar(texto, dry_run=False, log=print, estado=None, botoes=None):
    """botoes: lista de (texto, link) que viram botões clicáveis no Telegram."""
    if dry_run:
        extra = "".join(f"\n[botão] {t} -> {u}" for t, u in botoes or [])
        log("----- (dry-run) mensagem que seria enviada -----\n" + texto + extra + "\n-----")
        return True
    ok = False
    tel, chave = os.getenv("CALLMEBOT_PHONE"), os.getenv("CALLMEBOT_APIKEY")
    if tel and chave:
        texto_wpp = texto + "".join(f"\n{t}: {u}" for t, u in botoes or [])
        # mensagens longas são divididas (limite do link do CallMeBot)
        partes, atual = [], ""
        for bloco in texto_wpp.split("\n"):
            if len(atual) + len(bloco) > 900 and atual:
                partes.append(atual)
                atual = ""
            atual += bloco + "\n"
        partes.append(atual)
        for parte in partes:
            q = urllib.parse.urlencode({"phone": tel, "text": parte.strip(), "apikey": chave})
            try:
                resp = baixar("https://api.callmebot.com/whatsapp.php?" + q, tentativas=2)
                enviado = "error" not in resp.lower() or "queued" in resp.lower()
                log("[whatsapp] " + ("enviado" if enviado else "resposta inesperada: " + re.sub(r"<[^>]+>", " ", resp)[:200]))
                ok = ok or enviado
            except Exception as e:
                log(f"[whatsapp] falhou: {e}")
            time.sleep(4)
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat = chat_telegram(token, estado, log) if token else None
    if token and chat:
        partes = [texto[i : i + 3500] for i in range(0, len(texto), 3500)]
        teclado = (
            json.dumps({"inline_keyboard": [[{"text": t[:60], "url": u}] for t, u in botoes]}) if botoes else None
        )
        for n, parte in enumerate(partes):
            extra = {"reply_markup": teclado} if teclado and n == len(partes) - 1 else {}
            resp = telegram_api(
                token,
                "sendMessage",
                {"chat_id": chat, "text": para_html_telegram(parte), "parse_mode": "HTML",
                 "disable_web_page_preview": "true", **extra},
            )
            if not resp.get("ok"):  # se a formatação der problema, manda texto simples
                resp = telegram_api(token, "sendMessage", {"chat_id": chat, "text": parte.replace("*", ""), **extra})
            if resp.get("ok"):
                log("[telegram] enviado")
                ok = True
            else:
                log(f"[telegram] falhou: {resp.get('description')}")
    if not (tel and chave) and not token:
        log("[aviso] nenhum canal configurado (TELEGRAM_BOT_TOKEN ou CALLMEBOT_PHONE/CALLMEBOT_APIKEY)")
    return ok


# ---------------------------------------------------------------------- estado
def carregar_estado():
    try:
        return json.loads(ARQ_ESTADO.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {"alertas": {}, "ultimo_resumo": None, "ultima_verificacao": {}}


def salvar_estado(estado):
    ARQ_ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def deve_alertar(r, estado, ajustes):
    m = r.get("melhor")
    if not m or m["preco_final"] > r["produto"]["preco_alvo"]:
        return False
    ant = estado["alertas"].get(r["produto"]["nome"])
    if not ant:
        return True
    quando = datetime.fromisoformat(ant["quando"])
    if agora() - quando >= timedelta(hours=ajustes["realertar_depois_de_horas"]):
        return True
    return m["preco_final"] <= ant["preco"] - ajustes["realertar_se_cair_mais_reais"]


def resumo_markdown(resultados):
    """Tabela para a página da execução no GitHub Actions."""
    t = ["| Produto | Melhor preço | Loja | Cupom | Alvo |", "|---|---|---|---|---|"]
    for r in resultados:
        p = r["produto"]
        if r.get("erro") or not r.get("melhor"):
            t.append(f"| {p['nome']} | erro: {r.get('erro') or 'sem ofertas'} | | | {reais(p['preco_alvo'])} |")
            continue
        m = r["melhor"]
        t.append(
            f"| {p['nome']} | {reais(m['preco_final'])} | {m['loja']} | {m['cupom']['codigo'] if m['cupom'] else '-'} | {reais(p['preco_alvo'])} |"
        )
    return "\n".join(t)


# ------------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--teste", action="store_true")
    ap.add_argument("--resumo", action="store_true")
    ap.add_argument("--exemplo", action="store_true", help="manda um alerta de exemplo com o modelo mais perto do alvo")
    a = ap.parse_args()

    estado = carregar_estado()
    if a.teste:
        ok = enviar("✅ *Teste do bot de preços*: se você recebeu esta mensagem, está tudo configurado!", a.dry_run, estado=estado)
        if not a.dry_run:
            salvar_estado(estado)
        sys.exit(0 if ok or a.dry_run else 1)

    config = json.loads(ARQ_CONFIG.read_text(encoding="utf-8"))
    ajustes = config["ajustes"]
    resultados = analisar(config)

    print(resumo_markdown(resultados))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"### Verificação de {agora():%d/%m/%Y %H:%M}\n\n" + resumo_markdown(resultados) + "\n")

    if a.exemplo:
        com_preco = [r for r in resultados if r.get("melhor")]
        if com_preco:
            r = min(com_preco, key=lambda x: x["melhor"]["preco_final"] - x["produto"]["preco_alvo"])
            texto = "🧪 *EXEMPLO* — este preço ainda NÃO está no alvo, é só para você ver como chega o alerta\n\n" + msg_alerta(
                r, ajustes["cupons_por_loja_no_alerta"]
            )
            enviar(texto, a.dry_run, estado=estado, botoes=botoes_alerta(r))
        return

    alertas = [r for r in resultados if deve_alertar(r, estado, ajustes)]
    if alertas:
        for r in alertas:  # uma mensagem por modelo, cada uma com seus botões
            if enviar(msg_alerta(r, ajustes["cupons_por_loja_no_alerta"]), a.dry_run, estado=estado, botoes=botoes_alerta(r)):
                estado["alertas"][r["produto"]["nome"]] = {
                    "preco": r["melhor"]["preco_final"],
                    "quando": agora().isoformat(timespec="seconds"),
                }
    else:
        print("Nenhum produto abaixo do alvo agora.")

    hoje = agora().strftime("%Y-%m-%d")
    hora_ok = agora().hour >= ajustes["hora_resumo_diario"] and estado.get("ultimo_resumo") != hoje
    if a.resumo or (ajustes.get("resumo_diario") and hora_ok):
        if enviar(msg_resumo(resultados, estado), a.dry_run, estado=estado):
            estado["ultimo_resumo"] = hoje
            estado["precos_resumo"] = {
                r["produto"]["nome"]: r["melhor"]["preco_final"] for r in resultados if r.get("melhor")
            }

    for r in resultados:
        if r.get("melhor"):
            estado["ultima_verificacao"][r["produto"]["nome"]] = {
                "preco": r["melhor"]["preco_final"],
                "loja": r["melhor"]["loja"],
            }

    if not a.dry_run:
        salvar_estado(estado)

    if all(r.get("erro") for r in resultados):
        print("Todas as consultas falharam — o Zoom pode estar bloqueando ou mudou o site.")
        sys.exit(1)


if __name__ == "__main__":
    main()
