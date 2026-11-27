# Assistente Acadêmico 🎓

Um bot que roda sozinho toda manhã, lê tudo o que chega da faculdade (Google Classroom, e-mails
e o portal acadêmico eCampus/UFAM), entende avisos escritos em linguagem natural com IA e organiza a
agenda no **Notion**, no **Google Calendar** e no **Telegram**.

> Problema real que ele resolve: professores nem sempre cadastram provas e prazos como "atividade" no
> Classroom. Muitas vezes é só um aviso no mural ("na próxima segunda será nossa primeira prova") ou um
> e-mail do representante às 6h da manhã ("hoje não haverá aula"). Isso se perde fácil.

**Custo de operação: R$ 0** — roda no GitHub Actions (plano gratuito), interpreta os textos com a API gratuita do
Gemini e só recorre ao Claude (assinatura Pro já existente) se o Gemini ficar fora do ar.

---

## O que ele faz

| Fonte | O que lê | Como |
|---|---|---|
| Google Classroom (2 contas) | Atividades com prazo **e** avisos escritos no mural | API oficial (OAuth, somente leitura) |
| Gmail (pessoal + institucional) | E-mails de professores, representante, reitoria | API oficial (OAuth, somente leitura) |
| eCampus (portal da UFAM) | Notas parciais e faltas por disciplina | Login + endpoint interno da página |
| Site da UFAM | Notas da reitoria sobre suspensão de aulas (qualidade do ar, greve...) | Feed RSS + filtro por palavras-chave |

| Destino | O que recebe |
|---|---|
| **Notion** | Painel do semestre (grade da semana, prioridades, estudos, calendário e galeria de disciplinas) alimentado pelos bancos "Avaliações e Notas", "Disciplinas" (média, faltas, limite de faltas) e "Demandas" |
| **Google Calendar** | Um evento para cada prova, entrega, demanda e aula cancelada, com lembrete de 1 dia |
| **Telegram** | Resumo diário de manhã e, nas checagens seguintes, só o que chegou de novo |

Exemplo do resumo diário (só os próximos 7 dias, sem seções vazias):

```
🌅 Bom dia! Quarta, 21/10

⚠️ UFAM sem atividades presenciais (até Qui, 22/10) — Qualidade do ar

🔴 Hoje
• 10h — 1ª Prova Escrita (Sociologia do Trabalho)
• 23h59 — 2ª Lista de Exercícios (Comunicações Digitais)

🟠 Amanhã · 22/10
• 23h59 — Lab08 (Sistemas de Controle)

📅 Próximos dias
• Sex, 23/10 · 13h59 — Avaliação do projeto (Arquitetura)
• Seg, 26/10 — Entregar relatório de estágio

🆕 Novidades
📊 Arquitetura: nota nova! média 8.50

⏳ Pendentes
• Renovar matrícula na biblioteca — venceu Seg, 19/10
```

Projetos pessoais, cursos e vagas a acompanhar ficam no Notion mas fora do resumo (lista de palavras em
`resumo.ignorarDemandas`); eventos que já passaram (curso, consulta) não viram tarefa atrasada. Sem nada
marcado, a mensagem é só "Nenhum compromisso ou prazo nos próximos 7 dias.".

Depois do resumo, checagens extras (`--verificar`) leem só o que chegou desde a última execução e mandam
uma mensagem curta ("🔔 Chegou coisa nova") apenas se houver novidade.

---

## Arquitetura

```mermaid
flowchart LR
    subgraph Gatilho
        CJ["cron externo (cron-job.org)<br/>06:50 → workflow_dispatch"] --> GA
        CR["reserva: cron do GitHub Actions<br/>06:40 + tentativas até 13:30"] -.-> GA
    end
    GA["GitHub Actions<br/>python -m bot"]

    subgraph Fontes
        CL["Classroom API<br/>atividades + mural"]
        GM["Gmail API"]
        EC["eCampus<br/>notas e faltas"]
    end

    GA --> CL & GM & EC
    CL -->|prazos estruturados| PROC
    EC -->|tabela de notas| PROC
    GM -->|texto livre| LLM
    CL -->|avisos do mural| LLM
    LLM["Gemini (reserva: Claude Code headless)<br/>texto → JSON de eventos"] --> PROC

    PROC["Processamento<br/>deduplicação + estado"] --> NO["Notion API"]
    PROC --> CA["Google Calendar API"]
    PROC --> TG["Telegram Bot API"]
    PROC --> ST[("state.json<br/>commitado no repo")]
```

### Decisões técnicas

- **IA só onde precisa.** Atividades do Classroom e a tabela do eCampus são dados estruturados e são
  processados direto em Python. O modelo de linguagem só é chamado para **texto livre** (e-mails e avisos
  do mural), numa única chamada por dia com todos os itens novos. Isso reduz custo e erro.
- **Saída estruturada.** O prompt envia a grade de horários, as disciplinas (com apelidos) e a data de
  recebimento de cada item, e pede um JSON com `tipo`, `disciplina`, `data`, `data_fim`, `motivo` e
  `abrangencia` (uma disciplina ou a universidade toda). Datas relativas ("quinta que vem") são
  resolvidas a partir da data do e-mail, não da execução.
- **Contexto do que já existe.** Junto com os textos novos, o prompt recebe as provas e entregas já
  registradas (com códigos curtos `R1`, `R2`...). Duas regras de negócio saem daí:
  - quando o próprio professor **muda a data** de uma avaliação, vale a última informação: o item existente
    é atualizado (`"substitui": "R1"`) em vez de duplicado;
  - **aula cancelada nunca apaga prova**: se uma aula é suspensa (clima, greve, reunião) no dia de uma prova,
    os dois avisos são mostrados — o professor da prova pode não estar ciente da suspensão.
- **Disparo confiável.** O agendamento do GitHub Actions costuma atrasar ou pular horários, então quem
  dispara o workflow de manhã é um cron externo (cron-job.org) chamando o `workflow_dispatch` com um token
  restrito a este repositório. Se mais de um disparo chegar, o `state.json` garante que o resumo saia
  uma vez só.
- **IA sem custo.** Os textos livres vão para a API gratuita do **Gemini** (Flash-Lite, resposta em JSON);
  se um modelo estiver sobrecarregado, tenta o próximo da lista (`modelosGemini`). Se nenhum responder,
  tenta de novo a cada 5 minutos e, passados 15, o **Claude Code** em modo não interativo
  (`claude -p --output-format json`, token OAuth da assinatura Pro) interpreta aquela execução.
  Antes da troca, os dois rodaram em paralelo por duas semanas: 33 de 35 interpretações iguais.
- **Degradação graciosa.** Se nenhuma IA estiver disponível (ex.: limite de uso), um filtro por
  expressões regulares ainda detecta o urgente ("não haverá aula", "greve", "paralisação") e avisa de manhã;
  o dia fica marcado como pendente e o cron tenta de novo a cada hora, sem perder nenhum e-mail
  (a janela de leitura só avança após uma execução completa).
- **Idempotência.** Cada item tem um `ID externo` (`atividade:<curso>:<id>`, `email:<conta>:<id>`...)
  gravado no Notion; eventos do Calendar são mapeados no `state.json`. Rodar duas vezes não duplica nada.
  Se o professor muda o prazo no Classroom, só a data é atualizada — títulos e anotações editados à mão
  no Notion são preservados.
- **Estado sem banco de dados.** O `state.json` (o que já foi visto, últimas notas, mapeamento de eventos)
  é commitado de volta no próprio repositório ao fim de cada execução. Um `concurrency group` impede
  duas execuções simultâneas.
- **Falhas isoladas.** Cada fonte roda em um bloco próprio: se o eCampus sair do ar, Gmail e Classroom
  continuam e o problema aparece no resumo do Telegram.
- **Primeira execução silenciosa.** Na primeira vez, tudo o que já existe é importado sem gerar
  "novidades", para o Telegram não receber dezenas de mensagens.
- **Turmas descobertas sozinhas.** O bot lista as turmas ativas em que a conta é **aluna**; turmas novas
  (semestre seguinte) entram automaticamente e o modelo deduz a disciplina pelo nome. Uma turma com erro
  de permissão é pulada sem afetar as outras.
- **Agenda que se limpa.** Avaliações com data passada mudam para o status "Passou" e saem das prioridades,
  mas continuam no banco para o histórico de notas; suspensões de vários dias só saem quando terminam.
- **Notion → Calendar.** Tudo que tem data no Notion (inclusive o que é criado à mão) é espelhado no
  Google Calendar; se a data muda no Notion, o evento acompanha.
- **Fuso horário explícito.** Prazos do Classroom vêm em UTC e são convertidos para America/Manaus.
- **Engenharia reversa leve do eCampus.** A página de notas carrega a tabela via AJAX
  (`POST notasEFrequencia/getNotas` com ano e período); o bot chama esse endpoint direto e converte a
  tabela HTML em linhas, detectando notas ainda não lançadas.

### Quanto de IA ele gasta

O modelo só é chamado para **texto livre** (e-mails e avisos do mural): uma chamada por execução, e só se
chegou algo novo. O resto — atividades do Classroom, notas do eCampus, notícias da UFAM (filtradas por
palavras-chave), Notion e Agenda — é lido por código. Cada execução registra no log do Actions os tokens
usados.

| Jeito | Tokens por manhã (estimativa) |
|---|---|
| Este bot (1 chamada ao Gemini com os e-mails e avisos novos) | ~20 a 40 mil, na cota gratuita do Gemini; **zero** se não chegou nada; Claude só na reserva |
| Rotina do Claude Code que só dispara e confere o bot | ~175 a 220 mil (medido; quase tudo é o contexto fixo do Claude Code, vindo do cache) |
| Um agente fazendo tudo sozinho (abrir cada e-mail, cada turma, Notion e Agenda por ferramentas) | ~0,5 a 2 milhões |

O resumo feito pelo bot sai algo como **20 a 50 vezes mais barato** do que pedir a um agente para montar
tudo sozinho a cada manhã — e sempre no mesmo formato. Isso importa na assinatura Pro, que tem limite de uso.

### Segurança e privacidade

- Escopos OAuth mínimos: Gmail e Classroom **somente leitura**; no Calendar, só eventos.
- Nenhuma senha ou token no código: tudo em **GitHub Secrets** (`.env` local fica no `.gitignore`).
- Os scripts de configuração leem tokens com `getpass` e enviam secrets via stdin — nada aparece na tela
  nem no histórico do terminal.
- [Política de privacidade](https://samymallmann.github.io/assistente-academico/)

---

## Estrutura

```
bot/
  __main__.py          orquestração: coleta → interpreta → grava → resume
  gemini.py            chamada à API do Gemini (IA principal, troca de modelo se sobrecarregado)
  claude.py            prompt + chamada ao Claude Code (headless), usado como reserva
  palavras_chave.py    plano B por regex quando a IA está indisponível
  google_api.py        OAuth com refresh token por conta
  fontes/
    classroom.py       atividades (prazos) e avisos do mural
    gmail.py           e-mails novos desde a última execução
    ecampus.py         login e tabela de notas/faltas
  destinos/
    notion.py          avaliações, notas e consultas para o resumo
    calendario.py      criação/atualização idempotente de eventos
    telegram.py        envio do resumo (HTML)
scripts/
  autorizar_google.py  fluxo OAuth local (loopback) para gerar o refresh token
  configurar_telegram.py  descobre o chat_id e testa o bot
  salvar_segredo.py    guarda tokens no .env sem mostrar na tela
  enviar_secrets.py    envia o .env para os GitHub Secrets
config.example.json    disciplinas, grade, filtros de e-mail e IDs do Notion
.github/workflows/bot.yml
```

## Como usar no seu próprio semestre

1. Faça um fork **privado** e copie `config.example.json` para `config.json` com as suas disciplinas
   (no fork privado, remova `config.json` e `state.json` do `.gitignore`).
2. Crie um app OAuth "App para computador" no Google Cloud (Gmail, Classroom e Calendar APIs) e rode
   `python scripts/autorizar_google.py pessoal` (e `ufam`, se tiver conta institucional).
3. Crie um bot no @BotFather e rode `python scripts/configurar_telegram.py`.
4. Crie uma chave gratuita no Google AI Studio e rode `python scripts/salvar_segredo.py GEMINI_API_KEY`
   (opcional, para a reserva: `claude setup-token` e `python scripts/salvar_segredo.py CLAUDE_CODE_OAUTH_TOKEN`).
5. Crie uma integração interna no Notion, conecte à sua página e salve o `NOTION_TOKEN`.
6. `python scripts/enviar_secrets.py`, cadastre `ECAMPUS_USUARIO`/`ECAMPUS_SENHA` e crie a variável
   de repositório `BOT_ATIVO = true`.
7. Teste localmente com `python -m bot --teste` (não grava nada e imprime a mensagem).

## Stack

Python 3.12 · `requests` · Google Classroom / Gmail / Calendar APIs · Notion API · Telegram Bot API ·
Gemini API · Claude Code · GitHub Actions
