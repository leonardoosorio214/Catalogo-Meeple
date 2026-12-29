"""Gera dados.js com a sua coleção da Ludopedia.
Uso: pip install requests pillow
     LUDOPEDIA_TOKEN=... python sincronizar.py
Opcional: BGG_TOKEN=... (rank e dificuldade do BGG)
extras.json completa o que as APIs não trazem, por id da Ludopedia:
{"123": {"rankLudo": 10, "bggId": 13, "fotos": ["https://..."]}}
"""
import io, json, os, time
import xml.etree.ElementTree as ET
import requests
from PIL import Image

API = "https://ludopedia.com.br/api/v1"
ludo = requests.Session()
ludo.headers.update({"Authorization": "Bearer " + os.environ["LUDOPEDIA_TOKEN"],
                     "User-Agent": "minha-estante/1.0"})


def get(caminho, **params):
    r = ludo.get(API + caminho, params=params, timeout=30)
    r.raise_for_status()
    time.sleep(1)
    return r.json()


def colecao():
    pagina = 1
    while True:
        lote = get("/colecao", lista="colecao", page=pagina, rows=100).get("colecao", [])
        yield from lote
        if len(lote) < 100:
            return
        pagina += 1


def cor(url):
    try:
        img = Image.open(io.BytesIO(requests.get(url, timeout=30).content)).convert("RGB")
        img.thumbnail((60, 60))
        # prefere pixels saturados, ignorando fundo branco e preto
        r, g, b = max(img.getcolors(3600),
                      key=lambda c: c[0] * (max(c[1]) - min(c[1]) + 1))[1]
        return f"#{r:02x}{g:02x}{b:02x}"
    except Exception:
        return None


def bgg(nome, bgg_id):
    token = os.environ.get("BGG_TOKEN")
    if not token:
        return {}
    def xml(rota, **p):
        r = requests.get("https://boardgamegeek.com/xmlapi2/" + rota, params=p,
                         headers={"Authorization": "Bearer " + token}, timeout=30)
        r.raise_for_status()
        time.sleep(2)
        return ET.fromstring(r.content)
    try:
        if not bgg_id:
            item = xml("search", query=nome, type="boardgame", exact=1).find("item")
            if item is None:
                return {}
            bgg_id = item.get("id")
        t = xml("thing", id=bgg_id, stats=1)
        rank = t.find(".//rank[@name='boardgame']")
        peso = t.find(".//averageweight")
        saida = {}
        media = t.find(".//statistics/ratings/average")
        if media is not None and float(media.get("value")) > 0:
            saida["nota"] = round(float(media.get("value")), 1)
        if rank is not None and rank.get("value", "").isdigit():
            saida["rankBgg"] = int(rank.get("value"))
        if peso is not None and float(peso.get("value")) > 0:
            saida["dificuldade"] = round(float(peso.get("value")), 1)
        return saida
    except Exception as e:
        print("  BGG falhou:", nome, e)
        return {}


extras = {}
if os.path.exists("extras.json"):
    with open("extras.json", encoding="utf-8") as f:
        extras = json.load(f)

jogos = []
for item in colecao():
    i = item["id_jogo"]
    d = get(f"/jogos/{i}")
    nome = d.get("nm_jogo") or item["nm_jogo"]
    print(nome)
    extra = extras.setdefault(str(i), {})
    extra["nome"] = nome
    for campo, vazio in (("rankLudo", None), ("rankBgg", None), ("dificuldade", None),
                         ("nota", None), ("clinica", []), ("fotos", [])):
        extra.setdefault(campo, vazio)
    img = d.get("thumb") or item.get("thumb")
    if img:
        img = img.replace("_t.", ".")  # tenta a imagem maior
        if not requests.head(img, timeout=30).ok:
            img = d.get("thumb") or item.get("thumb")
    jogo = {"id": i, "nome": nome, "img": img, "cor": cor(img) if img else None,
            "min": d.get("qt_jogadores_min"), "max": d.get("qt_jogadores_max"),
            "tempo": d.get("vl_tempo_jogo"), "link": d.get("link") or item.get("link"),
            "fotos": [],
            "mecanicas": [m.get("nm_mecanica") for m in d.get("mecanicas") or []
                          if isinstance(m, dict) and m.get("nm_mecanica")]}
    jogo.update(bgg(d.get("nm_original") or nome, extra.get("bggId")))
    jogo.update({k: v for k, v in extra.items()
                 if k != "nome" and v not in (None, "", [])})
    jogos.append(jogo)

if not jogos:
    raise SystemExit("A coleção veio vazia; dados.js não foi alterado.")
with open("dados.js", "w", encoding="utf-8") as f:
    f.write("window.DADOS=" + json.dumps({"jogos": jogos}, ensure_ascii=False) + ";")
with open("extras.json", "w", encoding="utf-8") as f:
    json.dump(extras, f, ensure_ascii=False, indent=2)
print(len(jogos), "jogos sincronizados.")
