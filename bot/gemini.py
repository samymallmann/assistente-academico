"""Interpretação de e-mails e avisos pela API do Gemini (plano gratuito), com o mesmo prompt do Claude.

A chave fica no secret GEMINI_API_KEY. O modelo vem de config.json ("modeloGemini").
"""
import os

import requests

from .claude import extrair_json, montar_prompt
from .util import CONFIG

URL = "https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"


class GeminiIndisponivel(Exception):
    """Sem chave, limite do plano grátis atingido ou API fora do ar."""


def configurado() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def _modelos() -> list[str]:
    preferidos = CONFIG.get("modelosGemini") or [CONFIG.get("modeloGemini", "gemini-flash-lite-latest")]
    return list(dict.fromkeys(preferidos))


def interpretar(hoje, itens, registrados=None) -> dict:
    """Tenta os modelos em ordem; pula para o próximo se um estiver sobrecarregado ou sem cota."""
    chave = os.environ.get("GEMINI_API_KEY")
    if not chave:
        raise GeminiIndisponivel("GEMINI_API_KEY não configurada.")
    corpo = {
        "contents": [{"role": "user", "parts": [{"text": montar_prompt(hoje, itens, registrados)}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
    }
    erros = []
    for modelo in _modelos():
        try:
            r = requests.post(URL.format(modelo=modelo), json=corpo, timeout=60,
                              headers={"x-goog-api-key": chave})
        except requests.RequestException as e:
            erros.append(f"{modelo}: {e}")
            continue
        if r.status_code in (404, 429, 500, 503):
            erros.append(f"{modelo}: HTTP {r.status_code}")
            continue
        if r.status_code != 200:
            raise GeminiIndisponivel(f"Gemini respondeu HTTP {r.status_code}: {r.text[:300]}")
        dados = r.json()
        uso = dados.get("usageMetadata", {})
        print(f'Gemini ({modelo}): {uso.get("promptTokenCount", 0)} tokens de entrada e '
              f'{uso.get("candidatesTokenCount", 0)} de saída')
        try:
            texto = "".join(p.get("text", "") for p in dados["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError) as e:
            raise GeminiIndisponivel(f"Resposta do Gemini sem texto: {str(dados)[:300]}") from e
        return extrair_json(texto)
    raise GeminiIndisponivel("Nenhum modelo do Gemini respondeu: " + "; ".join(erros))


def testar() -> None:
    """Teste da chave: lista os modelos disponíveis e testa cada candidato com um aviso de exemplo."""
    from datetime import date
    chave = os.environ.get("GEMINI_API_KEY")
    if not chave:
        print("GEMINI_API_KEY não está configurada nos secrets.")
        raise SystemExit(1)
    r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", timeout=30,
                     headers={"x-goog-api-key": chave}, params={"pageSize": 200})
    print(f"Listar modelos: HTTP {r.status_code}")
    if r.status_code != 200:
        print(r.text[:500])
        raise SystemExit(1)
    nomes = [m["name"].removeprefix("models/") for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    print("Modelos com generateContent:", ", ".join(n for n in nomes if "flash" in n or "lite" in n))
    item = {"id": "teste:1", "origem": "E-mail", "de": "Professor", "assunto": "Aviso",
            "quando": f"{date.today().isoformat()}T10:00:00-04:00",
            "texto": "Pessoal, não haverá aula de Sistemas de Controle amanhã por motivo de reunião."}
    candidatos = _modelos()
    import time
    for modelo in dict.fromkeys(candidatos):
        CONFIG["modelosGemini"] = [modelo]
        inicio = time.time()
        try:
            res = interpretar(date.today(), [item], [])
            print(f"OK {modelo} em {time.time() - inicio:.0f}s:", res)
        except GeminiIndisponivel as e:
            print(f"FALHOU {modelo} em {time.time() - inicio:.0f}s:", str(e)[:200])


if __name__ == "__main__":
    testar()
