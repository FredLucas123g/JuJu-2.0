"""
Busca por texto (BM25) em Python puro, sem bibliotecas extras.

Serve pra Juju achar trechos relevantes: nos seus arquivos de conhecimento
e nas conversas antigas. Ignora acento e maiúscula e descarta palavras
muito comuns ("de", "que", "uma"...).
"""

import math
import re
import unicodedata

PALAVRAS_COMUNS = set("""
a o as os um uma uns umas de do da dos das em no na nos nas por pra para com
sem sob sobre ate ao aos que e ou mas se nao sim eu tu ele ela nos voce voces
eles elas me te lhe meu minha meus minhas seu sua seus suas isso isto esse essa
esses essas aquilo aquele aquela como quando onde qual quais quem porque pq
ser foi era sao ta tao muito muita mais menos ja so tambem entao ai la aqui
ter tem tinha vai vou fazer faz
""".split())

_PADRAO_PALAVRA = re.compile(r"[a-z0-9]+")


def _sem_acento(texto):
    base = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in base if not unicodedata.combining(c))


def tokenizar(texto):
    palavras = []
    for p in _PADRAO_PALAVRA.findall(_sem_acento(texto or "")):
        if p in PALAVRAS_COMUNS or len(p) < 2:
            continue
        if len(p) > 3 and p.endswith("s"):  # plural simples: casas -> casa
            p = p[:-1]
        palavras.append(p)
    return palavras


class Indice:
    def __init__(self, documentos, k1=1.5, b=0.75):
        """documentos: lista de textos. Devolve resultados por posição."""
        self.k1, self.b = k1, b
        self.tokens = [tokenizar(d) for d in documentos]
        self.tamanhos = [len(t) for t in self.tokens]
        total = len(documentos)
        self.media = (sum(self.tamanhos) / total) if total else 0.0
        self.frequencias = []
        contagem_docs = {}
        for toks in self.tokens:
            freq = {}
            for t in toks:
                freq[t] = freq.get(t, 0) + 1
            self.frequencias.append(freq)
            for t in freq:
                contagem_docs[t] = contagem_docs.get(t, 0) + 1
        self.idf = {
            t: math.log(1 + (total - n + 0.5) / (n + 0.5))
            for t, n in contagem_docs.items()
        }

    def buscar(self, consulta, k=3):
        """Devolve [(posicao, nota, termos_em_comum)] das melhores, só as
        que têm pelo menos 1 palavra em comum com a consulta."""
        termos = set(tokenizar(consulta))
        if not termos or not self.tokens:
            return []
        resultados = []
        for i, freq in enumerate(self.frequencias):
            comuns = [t for t in termos if t in freq]
            if not comuns:
                continue
            nota = 0.0
            tam = self.tamanhos[i] or 1
            for t in comuns:
                f = freq[t]
                denom = f + self.k1 * (1 - self.b + self.b * tam / (self.media or 1))
                nota += self.idf.get(t, 0.0) * (f * (self.k1 + 1)) / denom
            resultados.append((i, nota, len(comuns)))
        resultados.sort(key=lambda r: r[1], reverse=True)
        return resultados[:k]
