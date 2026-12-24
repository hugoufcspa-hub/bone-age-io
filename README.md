# BoneAge IO — IA Local para Idade Óssea (Greulich & Pyle)

Aplicativo desktop **100% local e offline** (sem nuvem) para leitura de radiografias de mão e punho pelo método **Greulich & Pyle (1959)** a partir de arquivos **DICOM (`.dcm`)**, gerando o **pré-laudo estruturado** pronto para copiar.

---

## Pacotes para Desktop (`release/`)

### 1. macOS (Apple Silicon — M1/M2/M3/M4) — Pronto para usar
- **Instalador DMG:** `release/BoneAgeIO-macOS.dmg` (abra e arraste `BoneAge IO.app` para `Applications`)
- **Arquivo ZIP:** `release/BoneAgeIO-macOS.zip`
- Já inclui Python, bibliotecas e todos os pesos da IA embutidos (~1 GB descompactado). Não precisa instalar nada nem ter internet.
- *Primeira abertura (Gatekeeper):* clique com o botão direito em `BoneAge IO.app` → **Abrir** → **Abrir**.

### 2. Windows 10 / 11
Como o executável nativo `.exe` precisa ser gerado em ambiente Windows (o macOS não compila binários Windows via PyInstaller), existem **2 formas prontas** no kit `release/BoneAgeIO-Windows-Kit.zip` (já com os modelos de IA embutidos):

1. **No próprio PC Windows (sem GitHub):**
   - Extraia `BoneAgeIO-Windows-Kit.zip` em um PC com **Python 3.12** ([python.org](https://www.python.org), marcando *Add Python to PATH*).
   - Para **gerar o `.exe` portátil** (que depois roda em qualquer outro PC Windows **sem Python**): dê duplo clique em **`build_windows.bat`**. Ao finalizar, copie a pasta `dist\BoneAge IO\` inteira e execute **`BoneAge IO.exe`**.
   - Para **abrir direto sem compilar**: dê duplo clique em **`abrir_no_windows.bat`**.
2. **Build automático na nuvem (GitHub Actions):**
   - Suba o projeto para um repositório privado no GitHub e execute o workflow `.github/workflows/build-desktop.yml` (aba **Actions** → *Run workflow*).
   - O próprio GitHub compila e disponibiliza para download o `BoneAgeIO-Windows.zip` com `BoneAge IO.exe` pronto (sem precisar instalar Python no seu Windows).

---

## Como funciona na prática

1. Arraste qualquer arquivo **DICOM (`.dcm`)** (ou PNG/JPEG) para a janela.
2. **Sexo**, **Lateralidade** e **Idade Cronológica** são preenchidos automaticamente do cabeçalho DICOM (com tag `DICOM`) e podem ser ajustados em 1 clique.
   - Se a lateralidade for **Direita**, a IA espelha horizontalmente a imagem internamente antes da leitura (mantendo sua visualização original) e inclui a nota técnica no laudo.
3. O **pré-laudo** (formato **Estruturado** ou **Conciso** para o Tasy) é gerado automaticamente com cálculo de **Z-score** e **±2 DP** segundo as tabelas normativas da **Brush Foundation (Greulich & Pyle, 1959)**.
4. Clique em **Copiar laudo** e arraste o próximo `.dcm` direto em cima da tela.

---

## Privacidade (LGPD) e Aviso Clínico

- **100% local e offline:** servidor interno apenas em `127.0.0.1`; nenhuma imagem ou dado sai do computador. Dados identificáveis do DICOM (nome, prontuário, data de nascimento) são descartados em memória.
- **Apoio ao diagnóstico:** gera pré-laudos e não substitui a revisão médica. Não detecta fraturas, displasias ósseas ou alterações de mineralização.
- **Modelos e licença:** usa pesos abertos `ianpan/bone-age` (ensemble 3-folds `convnextv2_tiny`, MAE 4,16 meses no conjunto de teste do RSNA Challenge) e `ianpan/bone-age-crop`, ambos sob licença **Apache-2.0** (sem registro clínico ANVISA/FDA).
