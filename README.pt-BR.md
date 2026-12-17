<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/banner-dark.svg">
  <img alt="deskreins: deixe qualquer agente de IA usar seu PC com Windows, com você no controle" src="docs/brand/banner-light.svg" width="720">
</picture>

<p>
  <a href="https://pypi.org/project/deskreins/"><img alt="PyPI" src="https://img.shields.io/pypi/v/deskreins?color=818CF8&label=pypi"></a>
  <a href="https://pypi.org/project/deskreins/"><img alt="Python" src="https://img.shields.io/pypi/pyversions/deskreins?color=38BDF8"></a>
  <a href="https://github.com/brunnoisrael/deskreins/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/brunnoisrael/deskreins/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://registry.modelcontextprotocol.io/v0/servers?search=io.github.brunnoisrael/deskreins"><img alt="MCP Registry" src="https://img.shields.io/badge/MCP%20Registry-listed-C084FC"></a>
  <img alt="Windows 10 | 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-2DD4BF">
  <a href="LICENSE"><img alt="Licença: MIT" src="https://img.shields.io/badge/license-MIT-64748B"></a>
</p>

<p>
  <b>Funciona com</b>&nbsp;
  <img alt="Claude Code" src="https://img.shields.io/badge/Claude%20Code-subagent-D97757?logo=anthropic&logoColor=white">
  <img alt="Codex" src="https://img.shields.io/badge/Codex%20CLI-skill-111827">
  <img alt="opencode" src="https://img.shields.io/badge/opencode-subagent-0EA5E9">
  <img alt="Gemini CLI" src="https://img.shields.io/badge/Gemini%20CLI-context-4285F4?logo=googlegemini&logoColor=white">
  <img alt="Cursor" src="https://img.shields.io/badge/Cursor-MCP-000000?logo=cursor&logoColor=white">
  <img alt="VS Code" src="https://img.shields.io/badge/VS%20Code-MCP-007ACC">
  <img alt="Claude Desktop" src="https://img.shields.io/badge/Claude%20Desktop-MCP-D97757?logo=anthropic&logoColor=white">
</p>

<p>
  <a href="README.md">English</a> · <b>Português (Brasil)</b>
</p>

<p>
  <a href="#-início-rápido">Início rápido</a> ·
  <a href="#-conecte-seu-agente">Conecte seu agente</a> ·
  <a href="#-ferramentas">Ferramentas</a> ·
  <a href="#️-modelo-de-segurança">Segurança</a> ·
  <a href="#-perguntas-frequentes">FAQ</a> ·
  <a href="#️-roadmap">Roadmap</a>
</p>

</div>

---

**deskreins** é um servidor [Model Context Protocol](https://modelcontextprotocol.io) que dá a agentes de
IA controle real de mouse e teclado num desktop Windows. Funciona em qualquer app, inclusive navegadores,
terminais e programas Win32 antigos. Um overlay discreto mostra na tela o que o agente está fazendo e por
quê. Uma tecla de atalho para tudo, e campos de senha sempre pedem sua permissão antes.

<div align="center">
  <img src="docs/images/overlay_acting.png" width="860" alt="O overlay sobre uma planilha: borda luminosa, cursor fantasma e o cartão de status com o objetivo e os últimos passos">
  <br><sub>O overlay como o deskreins desenha: borda animada, cursor fantasma e um cartão de status com o objetivo, os últimos passos e um botão Parar.</sub>
</div>

## ✨ Destaques

|  |  |
|---|---|
| 🎯 **Enxerga como gente, mira como programa** | `observe` devolve um screenshot com caixas numeradas *e* a árvore do UI Automation do Windows em texto (`[12] Button "Save" @(640,410)`). O agente clica por id ou por nome em vez de chutar pixels, e o `zoom` lê letra miúda. |
| 🔍 **Prova depois de cada ação** | Todo resultado termina com `after:`: `changed`, `no_change` ou `unverified`, a janela da frente, os elementos de UI que apareceram ou sumiram e se o texto digitado chegou mesmo ao campo. Passe `expect` e o servidor confere o resultado por você. Ids vencidos, janelas cobertas e coordenadas cuja tela mudou são recusados, em vez de clicar no lugar errado. |
| ⌨️ **Digitação que funciona** | Qualquer Unicode, vários monitores e DPI por monitor, qualquer combinação de teclas, inclusive <kbd>Win</kbd>. Textos longos são colados de uma vez, e sua área de transferência é restaurada e fica fora do histórico do Win+V. Apps como o Bloco de Notas novo embaralham teclas sintéticas rápidas; o deskreins não. |
| 🫱 **Você no controle** | Uma borda, um cartão de status e um cursor fantasma mostram cada passo, e ficam fora dos screenshots, então nunca piscam nem confundem o modelo. <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Pause</kbd> para tudo. Mexer no mouse pausa o agente. Campos de senha pedem permissão. |
| ⚡ **Menos idas e vindas** | `wait_for` retorna no instante em que uma janela ou um texto aparece, `batch` executa uma sequência previsível (validada antes, para no primeiro erro) e `set_value` preenche um campo numa chamada só, via UI Automation. |
| 🧩 **Feito para harnesses de agentes** | `deskreins install` configura um subagente `desktop` dedicado, uma skill e uma nota sempre ativa para Claude Code, Codex, opencode e Gemini CLI. Seu agente principal mantém o contexto pequeno e delega o trabalho de tela. |
| 📐 **Padrões primeiro** | Anotações de ferramentas MCP, instruções do servidor, resultados com `isError`, pacote no PyPI que roda com `uvx` e listagem no MCP Registry oficial. |

<div align="center">
  <img src="docs/images/card_approval.png" width="300" alt="Cartão de aprovação com Permitir, Sempre, Negar e Parar">
  &nbsp;
  <img src="docs/images/card_stopped.png" width="300" alt="Cartão de parada com o botão Retomar">
  &nbsp;
  <img src="docs/images/card_refused.png" width="300" alt="Cartão mostrando uma ação recusada">
</div>

## 🚀 Início rápido

> [!NOTE]
> Requer Windows 10 ou 11. Instale o [uv](https://docs.astral.sh/uv/getting-started/installation/) antes, ou use Python 3.11+ com `pipx`.

```powershell
uv tool install deskreins
deskreins install --client claude-code     # ou: codex, opencode, gemini
```

Abra seu agente e peça algo na tela, por exemplo *"abra o Excel e exporte o relatório do 3º trimestre em
PDF para Documentos"*. O overlay aparece enquanto ele trabalha.

## 🔌 Conecte seu agente

<details open>
<summary><b>Claude Code</b>: subagente <code>desktop</code> dedicado</summary>

```powershell
deskreins install --client claude-code                  # este projeto (.claude/)
deskreins install --client claude-code --scope global   # todos os projetos (~/.claude/)
```

Cria `.claude/agents/desktop.md` com o servidor declarado **inline**, então só esse subagente se conecta a
ele e sua sessão principal nunca carrega as ferramentas de tela. Também adiciona a skill
`desktop-control` e uma regra sempre ativa em `.claude/rules/`. Aceite o aviso de confiança da pasta na
primeira vez.

Ou instale como plugin (o mesmo subagente e a mesma skill; o servidor sobe com `uvx`), de dentro do
Claude Code 2.1.275 ou mais novo:

```text
/plugin install deskreins --marketplace brunnoisrael/deskreins
```
</details>

<details>
<summary><b>Codex CLI</b>: ferramentas mais uma skill</summary>

```powershell
deskreins install --client codex
```

Registra o servidor em `.codex/config.toml`, adiciona a skill `desktop-control` em `.agents/skills/` e
acrescenta um bloco curto e marcado ao `AGENTS.md`, sem mexer no resto do arquivo. Subagentes do Codex
herdam os servidores MCP do agente pai, então o próprio agente principal opera a tela, guiado pela skill.
</details>

<details>
<summary><b>opencode</b>: subagente <code>desktop</code> dedicado</summary>

```powershell
deskreins install --client opencode
```

Cria um subagente `desktop`, o único com permissão para usar as ferramentas (uma regra de deny cobre os
demais), mais a skill e uma entrada em `instructions` na configuração.
</details>

<details>
<summary><b>Gemini CLI</b>: ferramentas mais um guia no <code>GEMINI.md</code></summary>

```powershell
deskreins install --client gemini                  # este projeto (.gemini/, GEMINI.md)
deskreins install --client gemini --scope global   # ~/.gemini/
```

Adiciona o servidor ao `settings.json` sem `trust`, então você continua confirmando cada chamada, e
acrescenta o guia de operação num bloco marcado do `GEMINI.md`, sem mexer no resto do arquivo.
</details>

<details>
<summary><b>Cursor · VS Code · Claude Desktop · Windsurf · qualquer cliente MCP</b></summary>

Com um clique, onde o cliente permite (o servidor sobe com `uvx`, então instale o
[uv](https://docs.astral.sh/uv/) antes):

- **VS Code**: [Instalar no VS Code](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522deskreins%2522%252C%2522command%2522%253A%2522uvx%2522%252C%2522args%2522%253A%255B%2522deskreins%2522%255D%257D). Você revisa a entrada antes de ela ser adicionada.
- **Cursor**: cole este link na barra de endereços do navegador:
  `cursor://anysphere.cursor-deeplink/mcp/install?name=deskreins&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJkZXNrcmVpbnMiXX0%3D`
- **Claude Desktop**: baixe `deskreins-<versão>.mcpb` da
  [última release](https://github.com/brunnoisrael/deskreins/releases/latest) e abra o arquivo. O Claude
  Desktop cuida do Python sozinho; as opções da extensão oferecem o modo só-texto e o conjunto core de
  ferramentas.

Ou adicione esta entrada à mão:

```json
{
  "mcpServers": {
    "deskreins": { "command": "uvx", "args": ["deskreins"] }
  }
}
```

`deskreins config` imprime essa entrada apontando para a sua instalação. No VS Code, a chave principal é
`servers` em vez de `mcpServers`.
</details>

Para remover uma integração, rode `deskreins uninstall --client <nome>` com o mesmo `--scope`. Ele só apaga
arquivos que ele mesmo criou, faz backup de toda configuração que altera e não toca no resto do seu
`AGENTS.md` ou `GEMINI.md`.

<details>
<summary><b>Sem MCP? Use pelo terminal</b></summary>

Um agente que só roda comandos usa as mesmas ferramentas com `deskreins call`. A primeira chamada sobe
um daemon local que guarda a última observação, então os ids de um comando valem no seguinte:

```powershell
deskreins call observe
deskreins call click target=12 why="abrir o menu Arquivo"
deskreins call type text="olá" target="Pesquisar" why="pesquisar"
deskreins tools            # todas as ferramentas e seus parâmetros
deskreins daemon --stop    # ele também sai sozinho após 30 minutos parado
```

Os valores são lidos como JSON quando possível (`target=12`, `expect='{"text":"Salvo"}'`), senão como
texto. As capturas de tela viram arquivos de imagem e o caminho é impresso. O código de saída é 1 quando
a ferramenta devolveu erro. O daemon só escuta em 127.0.0.1 e exige um token guardado na sua pasta de
configurações.
</details>

## 🧰 Ferramentas

| Ferramenta | O que faz | Dica MCP |
|---|---|:---:|
| `observe` | Screenshot com caixas numeradas, elementos da janela da frente (com fallback OCR) e janelas abertas; aceita `delta=True` | 👁️ leitura |
| `screenshot` | Screenshot simples do desktop, de um monitor ou de uma região | 👁️ leitura |
| `zoom` | Visão ampliada de uma região, para texto pequeno | 👁️ leitura |
| `click` | Clica num id, num nome ou num ponto (aceita `background=True` via UIA / PostMessage) | ✍️ altera |
| `type` | Digita no controle focado ou num alvo, qualquer Unicode | ✍️ altera |
| `set_value` | Troca o valor de um campo via UI Automation e lê de volta | ✍️ altera |
| `invoke_menu` | Aciona um item de menu por caminho (ex. `File > Save`) sem abrir o menu | ✍️ altera |
| `key` | Pressiona qualquer tecla ou atalho: `ctrl+s`, `alt+f4`, `win+r` | ✍️ altera |
| `scroll` | Rola num alvo | ↕️ |
| `drag` | Arrasta entre dois alvos | ✍️ altera |
| `focus_window` | Traz uma janela para a frente por título, exe ou handle | ↕️ |
| `launch` | Abre um app (`notepad`, `msedge`, `shell:AppsFolder\…`), uma URL, uma página do Configurações (`ms-settings:bluetooth`) ou uma pasta e espera a janela | ✍️ altera |
| `wait_for` | Retorna assim que uma janela ou texto aparece, ou some (máx. 30 s) | 👁️ leitura |
| `batch` | Executa até 20 ações em ordem, validadas antes, parando no primeiro erro | ✍️ altera |
| `narrate` | Mostra o plano do agente no overlay | 👁️ leitura |
| `session_report` | Narrativa comportamental da sessão atual a partir do log encadeado | 👁️ leitura |
| `wait` | Pausa fixa, para quando não há nada específico a esperar | 👁️ leitura |
| `app_guide` | Atalhos, caminhos rápidos e armadilhas de apps comuns (Excel, Word, PowerPoint, navegadores, Explorer, Configurações, Bloco de Notas, Paint); o `observe` cita o guia do app em primeiro plano | 👁️ leitura |

Modelos pequenos se saem melhor com menos ferramentas: `deskreins install --client <nome> --tools core` oferece 11 delas (o `batch` continua rodando todas as ações).

Toda ação recebe um `why`, uma frase curta que aparece para você no overlay, e um `expect` opcional
(um texto ou janela que deve aparecer), que o servidor espera e confere. Os resultados são texto com
códigos estáveis. `ok` é sucesso. `stale_target`, `unexpected`, `busy`, `paused` e `bad_args` significam
"ajuste e tente de novo". `stopped`, `denied` e `blocked` significam "pare e avise o usuário". Recusas voltam com
`isError: true`.

## ⚙️ Como funciona

```mermaid
flowchart LR
    U([Você]) -. tecla de parada / assumir / aprovações .-> D
    A[Agente principal] -- objetivo + critério de pronto --> S[subagente desktop]
    S -- MCP stdio --> D[deskreins]
    D --> P[Percepção<br/>captura de tela + UI Automation]
    D --> I[Entrada<br/>SendInput · colagem atômica]
    D --> G[Proteções<br/>alvos vencidos · senha<br/>aviso de loop · lease de entrada]
    D --> O[Overlay<br/>PySide6 · fora da captura]
```

O ciclo do agente é **observar → agir → ler o `after:` → observar**. Os ids pertencem à observação que os
gerou. Se a janela se moveu, fechou ou foi coberta, a ação é recusada com `stale_target` em vez de cair em
outro lugar. O desenho segue a literatura e as recomendações públicas sobre agentes de uso do computador:
percepção híbrida UIA + set-of-marks (UFO2), verificação depois de cada ação e proteção contra loops, os
modos de falha mais comuns (MAST), e confirmação por consequência em vez de bloqueio por tipo de entrada
(documentação de computer use da Anthropic, OpenAI e Google).

## 🛡️ Modelo de segurança

O deskreins dá ao agente o mesmo poder que você tem no teclado. Ele foi feito para manter você informado
e capaz de interromper, não para fingir que o agente está numa sandbox.

- **Visível.** Uma borda animada e um cartão de status ficam na tela sempre que um agente age. O cartão
  mostra o objetivo, os últimos passos e um botão Parar.
- **Interrompível.** A tecla de parada funciona no sistema todo e solta teclas presas. Usar o mouse ou o
  teclado pausa o agente no meio da ação.
- **Segredos.** Digitar num campo de senha exige seu clique em *Permitir*. Esse texto é digitado tecla a
  tecla e nunca passa pela área de transferência. O log local de ações
  (`%APPDATA%\deskreins\actions.jsonl`) oculta todo texto digitado e é encadeado por hash:
  `deskreins log --verify` mostra se alguma entrada foi editada ou apagada.
- **Consequências, não cliques.** O agente é instruído a parar e perguntar antes de um passo final que
  você não pediu explicitamente: pagar, enviar uma mensagem, apagar de vez, aceitar termos. Com
  `confirm_consequential = true` isso vira regra: cliques em botões como *Enviar*, *Pagar* ou *Excluir*
  esperam seu *Permitir* no overlay. Apps em `denied_apps` nunca são tocados.
- **Prompt injection.** Texto na tela não é confiável, e toda observação marca esse texto como dado. Nenhuma
  ferramenta impede totalmente que um modelo seja enganado pelo que lê, então supervisione agentes em sites
  e documentos que você não conhece.

> [!WARNING]
> Use agentes com o deskreins numa máquina e numa conta em que você aceita que eles mexam. Para trabalho
> sem supervisão ou experimental, prefira um usuário Windows separado ou uma VM.

## ⚙️ Configuração

Opcional. As configurações ficam em `%APPDATA%\deskreins\config.toml`:

```toml
stop_hotkey = "ctrl+alt+pause"
denied_apps = ["keepass.exe"]     # nunca tocados
confirm_password_typing = true
confirm_consequential = false     # true: pergunta antes de clicar em Enviar, Pagar, Excluir, Publicar...
semantic_after = true             # depois de cada ação, compara também os elementos de UI da janela
uia_click = true                  # clique em botões/caixas via UI Automation, mouse como reserva
uia_type = true                   # texto em campo vazio via UI Automation, teclado como reserva
coordinate_guard = true           # recusa clique por coordenada se a tela ali mudou
language = "auto"                 # texto do overlay: auto (idioma do Windows), en, pt
bubble_corner = "bottom-right"
max_image_edge = 1568             # maior lado do screenshot enviado ao modelo
vision = "on"                     # "off": só texto, para modelos que não leem imagem
```

Para um modelo só-texto, `deskreins install --client <nome> --vision off` grava a opção na
configuração do cliente; `observe(image=false)` dispensa o screenshot numa chamada.

## ❓ Perguntas frequentes

<details>
<summary><b>Por que um subagente em vez de dar as ferramentas ao meu agente principal?</b></summary>

Screenshots e árvores de UI são grandes. Um subagente dedicado tira isso do contexto do seu agente de
código, recebe um prompt focado (observar → agir → verificar, done/partial/blocked) e devolve um relatório
curto. É o padrão "agentes como ferramentas" que a Anthropic e a OpenAI recomendam.
</details>

<details>
<summary><b>O que muda em relação a outros servidores MCP para Windows?</b></summary>

A maioria expõe entrada crua. O deskreins acrescenta o que o agente precisa para terminar tarefas reais e
o que você precisa para confiar nele: retorno honesto depois de cada ação, recusa de alvos vencidos, aviso
de loop, digitação confiável, um overlay que nunca pisca, tecla de parada com pausa ao assumir o controle,
e instaladores que configuram um subagente de verdade em cada harness.
</details>

<details>
<summary><b>Funciona com modelos locais ou gratuitos?</b></summary>

Sim. Qualquer modelo que chame ferramentas MCP e leia imagens consegue usar. Os prompts foram escritos
pensando também em modelos mais fracos: dizem o que o agente *pode* fazer, proíbem restrições inventadas e
trazem um bloco de persistência para o agente não parar depois de um passo.
</details>

<details>
<summary><b>Ele clica em "Sim" no UAC ou controla apps de administrador?</b></summary>

Não. O Windows roda o UAC numa área de trabalho segura que ignora entrada sintética, então quem clica em
"Sim" é você. Janelas rodando como administrador não recebem entrada de um processo comum (UIPI); o
deskreins avisa e pede para reabrir o app normalmente.
</details>

<details>
<summary><b>macOS ou Linux?</b></summary>

Por enquanto não. O deskreins é construído sobre Win32, UI Automation e SendInput.
</details>

## 🚧 Limitações conhecidas

- Só Windows, e uma sessão interativa: a que está logada.
- A cobertura do UIA depende do app. Apps muito baseados em canvas (jogos, algumas telas Electron ou Qt)
  expõem poucos elementos, e aí o agente trabalha pelo screenshot.
- Área de Trabalho Remota e visualizadores de VM repassam a entrada, mas escondem a árvore de UI interna.

## 🗺️ Roadmap

A direção: toda ação devolve a prova do que aconteceu, por qual caminho e com que confiança, e um
benchmark público mostra o quanto isso muda o resultado do mesmo modelo.

**Entregue**
- [x] `wait_for`, `set_value`, `batch`, portão opcional de consequência, instalador do Gemini CLI · *0.2*
- [x] Prova depois de cada ação: `changed` / `no_change` / `unverified`, os elementos de UI que
  apareceram ou sumiram e a leitura de volta do texto digitado · *0.2*
- [x] `expect` em toda ação, conferido pelo servidor; um batch para no primeiro que falhar · *0.2*
- [x] Espera adaptativa, que retorna assim que a tela estabiliza, e uma guarda que recusa clique
  por coordenada quando a tela ali mudou desde a observação · *0.2*
- [x] Log de ações encadeado por hash, com `deskreins log --verify` e `--report` · *0.2+*
- [x] Benchmark público (`deskreins-bench`) e harness head-to-head, incluindo tarefas de prompt
  injection nativas do Windows (notificações, pop-ups, documentos) · *0.3*
- [x] Ações em segundo plano (`click(background=True)`): `Invoke`/`Toggle`/`SelectionItem`/`ExpandCollapse`
  do UIA, `PostMessage` Win32, `needs_foreground` explícito, `invoke_menu`, checagens UWP/UIPI e
  rota no `after:` · *0.3*
- [x] Espera assistida por eventos do UI Automation (`UiaEventCounter`, `wait_quiescence`) · *0.3*
- [x] OCR fallback (`Windows.Media.Ocr`) restrito às lacunas do UI Automation · *0.3*
- [x] Confirmações por risco e helper de MCP elicitation (sempre fora de form-mode para senhas) · *0.3*
- [x] Defesas de prompt injection do desktop: datamarking opcional, guarda de janela/toast nova e
  proveniência entre apps · *0.3*
- [x] Observações compactas: poda de árvore, modo delta opt-in (MDL) e deduplicação de imagem · *0.3*
- [x] Idioma espanhol (`es`) no overlay além de inglês e português · *0.3*
- [x] Resolvedor bayesiano conformal (`ConformalResolver`) e bandit Thompson sampling (`ExecutionBandit`) · *0.3*
- [x] Impressões digitais de tela e grafo de transição de Markov por app (`screen_fingerprint`, `TransitionGraph`) · *0.3*
- [x] Observação por valor da informação (VOI) e zoom dimensionado pela incerteza (`voi`) · *0.3*
- [x] Detecção estatística de loops (`LoopGuard`) e interface plugável `LocalGrounder` · *0.3*

**Próximos**
- [x] Releases com proveniência: `SHA256SUMS.txt` + GitHub build provenance attestations · *0.3.1*
- [ ] Binário standalone assinado com Authenticode (quando um certificado Windows estiver configurado)

Ideias e votos são bem-vindos nas [issues](https://github.com/brunnoisrael/deskreins/issues).

## 🛠️ Desenvolvimento

```powershell
git clone https://github.com/brunnoisrael/deskreins
cd deskreins
uv sync
uv run pytest -m "not gui"   # suíte rápida, não abre janelas
uv run pytest -m gui         # usa o desktop de verdade: abre o Bloco de Notas e o overlay
uv run ruff check src tests
```

Veja o [CONTRIBUTING.md](CONTRIBUTING.md). As versões saem por tag: um push de `vX.Y.Z` publica no PyPI via
trusted publishing e no MCP Registry oficial como `io.github.brunnoisrael/deskreins`. Relate
vulnerabilidades de forma privada, como descrito no [SECURITY.md](SECURITY.md).

## 🙏 Agradecimentos

Construído sobre o [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk),
[PySide6](https://doc.qt.io/qtforpython-6/), [comtypes](https://github.com/enthought/comtypes) e
[Pillow](https://python-pillow.org). O desenho se apoia em pesquisa pública sobre agentes de uso do
computador, em especial UFO2, OSWorld e a taxonomia de falhas MAST, e nas recomendações de computer use
publicadas pela Anthropic, OpenAI e Google.

## 📄 Licença

[MIT](LICENSE) © Brunno Israel

<div align="center">
  <sub>Se o deskreins te poupa cliques, uma ⭐ ajuda outras pessoas a encontrá-lo.</sub>
</div>
