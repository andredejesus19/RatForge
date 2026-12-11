<p align="center">
  <img src="assets/icon.png" alt="RatForge Logo" width="140" />
</p>

<h1 align="center">RatForge</h1>

<p align="center">
  <strong>Mapeador inteligente de botões laterais e perfis por aplicativo para mouses no Windows — construído em Python, Flet e Win32 API.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/UI-Flet%200.28.3-02569B?logo=flutter&logoColor=white" alt="Flet" />
  <img src="https://img.shields.io/badge/Platform-Windows%20(Win32%20%2F%20WMI)-0078D6?logo=windows&logoColor=white" alt="Windows" />
  <img src="https://img.shields.io/badge/License-MIT-green" alt="MIT License" />
</p>

---

## Por que o RatForge existe?

Mouses com software nativo de customização de botões laterais e macros costumam custar mais de R$ 300, enquanto modelos acessíveis (~R$ 50) entregam o mesmo hardware físico (botões **X1** e **X2**), mas sem nenhum aplicativo para remapeá-los.

O **RatForge** nasceu para resolver essa limitação via código: um aplicativo leve de bandeja para Windows que monitora a conexão real do mouse por hardware (**VID/PID**), intercepta os botões laterais em baixo nível (**Win32 API**) e permite configurar atalhos globais, combinações simultâneas (**Chord**) e **perfis automáticos por aplicativo ativo**.

---

## Principais Recursos

- **Ativação dinâmica por Hardware ID (WMI):** Monitora `Win32_DeviceChangeEvent` e só instala o hook enquanto o mouse configurado (dongle 2.4 GHz e/ou Bluetooth, via `VID_XXXX&PID_YYYY`) estiver conectado. Ao desconectar o mouse, o hook é removido automaticamente e o touchpad segue intacto.
- **Interceptação limpa via Win32 (`WH_MOUSE_LL`):** Cancela o evento nativo de Voltar/Avançar do Windows antes que chegue ao aplicativo alvo, sem travar o cursor nem interferir em clique esquerdo, direito ou scroll.
- **3 gatilhos configuráveis:** Botão lateral traseiro (**X1**), botão lateral frontal (**X2**) e combinação simultânea (**Chord — X1 + X2**).
- **Perfis por aplicativo ativo:** Detecta a janela em primeiro plano (`GetForegroundWindow` + `QueryFullProcessImageNameW`), varre aplicativos instalados extraindo seus ícones nativos e aplica atalhos específicos por `.exe`.
- **Atalhos prontos e gravação personalizada:** Inclui `Copiar`, `Colar`, `Recortar`, `Desfazer`, `Alt+Tab`, `Win+Tab`, troca de Áreas de Trabalho Virtuais (`Ctrl+Win+Setas`), `Fechar/Reabrir Aba`, `Avançar/Voltar` e gravador de combinações customizadas.
- **Experiência nativa de desktop:** Interface em **Flet**, execução silenciosa na bandeja do sistema (`pystray`), bloqueio de instância única (Mutex), inicialização opcional com o Windows sem permissão de administrador (`HKCU\...\Run\RatForge`) e instalador/desinstalador integrado (`%LOCALAPPDATA%\Programs\RatForge`).

---

## Arquitetura do Projeto

| Módulo | Responsabilidade |
| --- | --- |
| `main.py` | Ponto de entrada silencioso (a janela é aberta apenas pelo menu da bandeja). |
| `gerenciador/app.py` | Orquestra ciclo de vida: bandeja, monitor WMI, hook, perfis ativos e encerramento. |
| `gerenciador/device_monitor.py` | Escuta eventos `Win32_DeviceChangeEvent` (WMI) e valida dispositivos conectados. |
| `gerenciador/matching.py` | Normaliza e valida identificadores (`VID/PID` ou nome), recusando termos genéricos (`mouse`, `usb`, `hid`, `bluetooth`). |
| `gerenciador/mouse_hook.py` | Hook Win32 `WH_MOUSE_LL` que intercepta `WM_XBUTTONDOWN` / `WM_XBUTTONUP` e gerencia X1, X2 e Chord. |
| `gerenciador/active_window.py` | Identifica o `.exe` da janela em primeiro plano, lista apps instalados e extrai ícones nativos em PNG. |
| `gerenciador/actions.py` | Catálogo de atalhos, sanitização, gravador de teclas e envio desacoplado em thread própria. |
| `gerenciador/gui.py` | Interface gráfica em Flet (onboarding, dispositivos, atalhos globais e perfis por app). |
| `gerenciador/tray.py` | Ícone e menu contextual da bandeja do Windows (`pystray`). |
| `gerenciador/config_store.py` | Persistência estruturada em `config.json` (dispositivos salvos, ações e `app_profiles`). |
| `gerenciador/startup.py` | Gerencia entrada de inicialização no Registro do usuário (`HKCU\...\Run\RatForge`). |
| `gerenciador/installer.py` | Instalação/desinstalação completa no Windows (registro `Uninstall`, Desktop e Menu Iniciar compatível com OneDrive). |
| `gerenciador/single_instance.py` | Garante apenas uma instância ativa do RatForge por sessão. |
| `gerenciador/paths.py` | Resolução de caminhos em modo desenvolvimento e empacotado (`PyInstaller`). |
| `descobrir_mouse.ps1` | Script PowerShell auxiliar para identificar rapidamente os `VID/PID` conectados. |

---

## Por que o hook não usa apenas a biblioteca `mouse`?

No Windows, a biblioteca `mouse` sempre encadeia `CallNextHookEx`, fazendo com que o sistema operacional ainda execute **Voltar/Avançar** por baixo do atalho configurado. O módulo `gerenciador/mouse_hook.py` implementa diretamente um hook `WH_MOUSE_LL` via `ctypes` e retorna `1` nos eventos `WM_XBUTTONDOWN` / `WM_XBUTTONUP` mapeados — descartando o clique original no Windows enquanto o atalho escolhido é disparado em uma thread separada para nunca travar o cursor.

---

## Como Executar em Desenvolvimento

Requisitos: **Windows 10/11** e **Python 3.11 ou 3.12** (versão compatível com `flet==0.28.3`).

```powershell
git clone https://github.com/andredejesus19/RatForge.git
cd RatForge
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pythonw main.py
```

> Usar `pythonw` inicia o aplicativo diretamente na bandeja do sistema sem abrir janela de console.

---

## Descobrindo o VID/PID do seu Mouse

Você pode selecionar o dispositivo diretamente pela aba **Dispositivos** dentro do RatForge ou rodar o script auxiliar em PowerShell (teste uma vez no dongle 2.4 GHz e outra no Bluetooth, se o seu mouse tiver os dois modos):

```powershell
powershell -ExecutionPolicy Bypass -File .\descobrir_mouse.ps1
```

Exemplo informando dongle + Bluetooth simultaneamente (separados por vírgula):

```text
VID_046D&PID_C52B, VID_046D&PID_B02A
```

---

## Gerando o Executável (`RatForge.exe`)

Com o ambiente virtual ativo na raiz do repositório:

```powershell
pyinstaller --noconsole --onefile --clean --name RatForge --icon assets/icon.ico --add-data "assets;assets" --hidden-import wmi --hidden-import win32com --hidden-import win32com.client --hidden-import pythoncom --hidden-import pywintypes --hidden-import win32api --hidden-import win32timezone --hidden-import mouse --hidden-import keyboard --hidden-import pystray --hidden-import PIL --hidden-import PIL.Image --hidden-import PIL.ImageDraw --hidden-import flet_desktop --collect-submodules win32com --collect-all flet --collect-all flet_desktop --collect-all pystray --collect-all PIL main.py
```

O executável será gerado em `dist\RatForge.exe`.

---

## Limitações Conhecidas

- **Janelas elevadas (UIPI):** Aplicativos abertos como Administrador não aceitam injeção de teclado de um processo padrão. Caso precise dos atalhos em apps elevados, execute o RatForge como Administrador.
- **Alertas de antivírus:** Hooks globais de mouse (`WH_MOUSE_LL`) podem gerar falsos positivos em alguns antivírus. Todo o processamento é 100% local e nenhum evento é enviado para fora da máquina.
- **Receptores 2.4 GHz:** Enquanto o dongle USB permanecer conectado, o Windows o considera presente mesmo com o mouse desligado; no modo Bluetooth, o dispositivo some da lista assim que desconecta.
- **Serviço WMI:** A detecção automática depende do serviço WMI do Windows estar ativo; caso falhe temporariamente, o log (`gerenciador.log`) registra o erro sem derrubar o hook já instalado.

---

## Licença

Distribuído sob a licença **MIT**. Veja `LICENSE` para mais informações.
