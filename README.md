# SmartDiagnostic USB — Testador de Hardware Híbrido para Diagnóstico Autônomo

## 👥 Integrantes
- **Pedro Augusto da Silva Abreu** — Desenvolvimento do motor de diagnóstico em Python, integração de sensores e automação de envio via SMTP/SSL.
- **Bruno Cruz Voltezou** — Arquitetura do ambiente Linux Live USB, configuração de inicialização automática (`autostart`), testes de bancada e documentação técnica.
- **Orientador:** Prof. Helio Lourenço Esperidião Ferreira (Universidade do Vale do Paraíba — Univap).

## 📌 Descrição
O **SmartDiagnostic USB** é um sistema portátil e autônomo de diagnóstico físico de hardware projetado para operar a partir de um pendrive inicializável (Live USB) com Lubuntu 24.04 LTS. O objetivo é eliminar a dependência do sistema operacional instalado no disco do usuário (que pode estar corrompido ou inoperante), realizando automaticamente testes de integridade e estresse em 7 subsistemas críticos (Placa-mãe/BIOS, CPU, RAM, Armazenamento, GPU, Bateria e Rede), exibindo um laudo hierárquico com parecer executivo (`APROVADO`, `ATENÇÃO` ou `FALHA`) e enviando o relatório técnico por e-mail criptografado.

## 🛠️ Tecnologias
- **Sistema Operacional / Ambiente:** Linux Lubuntu 24.04 LTS (Live USB com persistência) e LXQt Autostart (`.desktop`).
- **Backend / Orquestração:** Python 3 (`subprocess`, `shutil`, `smtplib`, `email`, `ssl`, `os`, `re`).
- **Utilitários de Diagnóstico (Linux):** `stress-ng`, `memtester`, `smartmontools` (`smartctl`), `lm-sensors` (`sensors`), `dmidecode`, `hdparm`, `upower`, `pciutils` (`lspci`), `iproute2` e `iputils-ping`.
- **Armazenamento / Saída:** Geração de laudo estruturado em texto plano (`laudo_diagnostico.txt`) e envio remoto via protocolo SMTP sobre SSL/TLS (porta 465). *(Não utiliza banco de dados relacional tradicional).*

## ⚙️ Como executar

1. **Clone o repositório:**
   ```bash
   git clone https://github.com/Pedro-Augusto71/Smartdiagnostic-usb.git
   cd Smartdiagnostic-usb
   ```

2. **Instale as dependências do sistema no Lubuntu:**
   ```bash
   chmod +x scripts/instalar_dependencias.sh
   sudo ./scripts/instalar_dependencias.sh
   ```

3. **Configure as credenciais de e-mail (opcional para envio remoto):**
   Copie o arquivo de exemplo e insira o e-mail remetente e a Senha de App do Gmail:
   ```bash
   cp .env.example .env
   nano .env
   ```
   *(Ou preencha diretamente as variáveis de e-mail no script principal `diagnostico.py`).*

4. **Configure a inicialização automática no Live USB (opcional):**
   ```bash
   mkdir -p ~/.config/autostart
   cp scripts/diagnostico.desktop ~/.config/autostart/
   ```

5. **Execute o sistema manualmente:**
   ```bash
   sudo python3 diagnostico.py
   ```

## 🗄️ Persistência e Laudos Gerados
Este sistema foi projetado para rodar em memória volátil via Live USB sem alterar os dados do disco da máquina avaliada, dispensando servidores de banco de dados. Os resultados são persistidos localmente em `/home/lubuntu/laudo_diagnostico.txt` e encaminhados por e-mail ao técnico responsável.

## 📚 Referências e Documentação
- Artigo técnico completo (modelo INIC/Univap 2026): `docs/Artigo_INIC_2026_Final-v2.docx`
- Referências bibliográficas (ABNT NBR 6023/2018): `docs/referencias-abnt.md`
  - LUTZ, M. *Learning Python*. 5. ed. Sebastopol: O'Reilly Media, 2013.
  - NEGUS, C. *Linux Bible*. 10. ed. Indianapolis: John Wiley & Sons, 2020.
  - TANENBAUM, A. S.; BOS, H. *Sistemas Operacionais Modernos*. 4. ed. São Paulo: Pearson Education do Brasil, 2016.

## 🔗 Repositório
https://github.com/Pedro-Augusto71/Smartdiagnostic-usb
