import subprocess
import datetime
import smtplib
import ssl
import shutil
import re
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart


# Códigos de cores ANSI para exibição limpa no terminal
class Cores:
    VERDE = "\033[92m"
    AMARELO = "\033[93m"
    VERMELHO = "\033[91m"
    CIANO = "\033[96m"
    NEGRITO = "\033[1m"
    RESET = "\033[0m"


def encontrar_disco_principal():
    """Lista discos fixos e ignora volumes virtuais (zram, loop) e removíveis."""
    resultado = subprocess.run(
        ['lsblk', '-d', '-n', '-o', 'NAME,RM,TYPE'],
        capture_output=True,
        text=True
    )

    for linha in resultado.stdout.splitlines():
        colunas = linha.split()
        if len(colunas) >= 3:
            nome, removivel, tipo = colunas[0], colunas[1], colunas[2]
            if tipo == 'disk' and removivel == '0' and 'zram' not in nome and 'loop' not in nome:
                return f"/dev/{nome}"

    return None


def executar_comando(comando, timeout=60):
    """Executa um comando no terminal do Linux e retorna (returncode, stdout, stderr)."""
    try:
        resultado = subprocess.run(
            comando,
            shell=True,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout
        )
        return resultado.returncode, resultado.stdout, resultado.stderr
    except subprocess.TimeoutExpired:
        return 124, "", "Tempo limite excedido na execução do comando."
    except Exception as erro_fatal:
        return -1, "", str(erro_fatal)


def obter_temperaturas_sensors():
    """Tenta ler temperaturas via lm-sensors, se instalado."""
    if not shutil.which("sensors"):
        return []
    codigo, saida, _ = executar_comando("sensors", timeout=10)
    if codigo != 0 or not saida:
        return []

    leituras = []
    for linha in saida.splitlines():
        if "°C" in linha and (":" in linha or linha.strip().startswith(("Core", "Package", "Tctl", "edge", "Composite"))):
            leituras.append(linha.strip())
    return leituras[:5]


def testar_cpu():
    """Coleta informações da CPU, temperaturas (se disponíveis) e executa estresse com stress-ng."""
    print("[*] Iniciando diagnóstico e teste de CPU. Aguarde...")
    linhas_info = []

    cod_cpu, out_cpu, _ = executar_comando("lscpu", timeout=10)
    if cod_cpu == 0:
        campos_interesse = ("Model name:", "Architecture:", "CPU(s):", "Thread(s) per core:", "CPU max MHz:", "CPU min MHz:")
        for linha in out_cpu.splitlines():
            if linha.startswith(campos_interesse):
                linhas_info.append(linha.strip())

    temps = obter_temperaturas_sensors()
    for t in temps:
        linhas_info.append(f"Temp: {t}")

    if not shutil.which("stress-ng"):
        return {
            "status": "ATENÇÃO",
            "resumo": "stress-ng não instalado",
            "detalhes": linhas_info
        }

    comando = "stress-ng --cpu 0 --timeout 10s --metrics-brief"
    codigo, _, erro = executar_comando(comando, timeout=30)

    if codigo == 0:
        for linha in erro.splitlines():
            if "bogo ops" in linha:
                linhas_info.append(linha.strip())
        return {
            "status": "APROVADO",
            "resumo": "Estresse concluído sem falhas",
            "detalhes": linhas_info
        }

    return {
        "status": "FALHA",
        "resumo": f"Erro durante estresse (código {codigo})",
        "detalhes": linhas_info
    }


def obter_ram_livre_mb():
    """Lê a quantidade de memória RAM disponível (em MB) no sistema."""
    codigo, saida, _ = executar_comando("free -m", timeout=10)
    if codigo == 0:
        for linha in saida.splitlines():
            if linha.startswith("Mem:"):
                partes = linha.split()
                if len(partes) >= 7 and partes[6].isdigit():
                    return int(partes[6])
    return 512


def obter_topologia_ram():
    """Extrai informações de slots/módulos de RAM via dmidecode, se disponível."""
    if not shutil.which("dmidecode"):
        return []
    codigo, saida, _ = executar_comando("dmidecode -t memory", timeout=10)
    if codigo != 0 or not saida:
        return []

    modulos = []
    bloco_atual = []
    for linha in saida.splitlines():
        if linha.strip() == "Memory Device":
            if bloco_atual:
                modulos.append(bloco_atual)
            bloco_atual = []
        elif bloco_atual is not None and linha.strip():
            bloco_atual.append(linha.strip())
    if bloco_atual:
        modulos.append(bloco_atual)

    resumo = []
    for idx, mod in enumerate(modulos, start=1):
        tamanho = next((l for l in mod if l.startswith("Size:")), "Size: Unknown")
        tipo = next((l for l in mod if l.startswith("Type:")), "")
        velocidade = next((l for l in mod if l.startswith("Speed:")), "")
        if "No Module Installed" not in tamanho:
            resumo.append(f"Módulo {idx}: {tamanho} | {tipo} | {velocidade}".strip(" |"))
    return resumo[:6]


def testar_ram():
    """Inicia o teste de RAM alocando 80% da RAM disponível e coleta topologia."""
    ram_disponivel = obter_ram_livre_mb()
    ram_para_teste = max(64, int(ram_disponivel * 0.8))
    topologia = obter_topologia_ram()

    print(f"[*] Iniciando teste de RAM ({ram_para_teste} MB alocados)...")

    detalhes = [f"RAM testada: {ram_para_teste} MB (de {ram_disponivel} MB livres)"] + topologia

    if not shutil.which("memtester"):
        return {
            "status": "ATENÇÃO",
            "resumo": "memtester não instalado",
            "detalhes": detalhes
        }

    comando = f"memtester {ram_para_teste}M 1"
    codigo, saida, _ = executar_comando(comando, timeout=180)

    if codigo == 0:
        erros_fisicos = 0
        for linha in saida.splitlines():
            if "FAILURE" in linha or "error" in linha.lower():
                detalhes.append(f"[!] {linha.strip()}")
                erros_fisicos += 1
        if erros_fisicos == 0:
            detalhes.append("Nenhum erro físico detectado na memória.")
            return {
                "status": "APROVADO",
                "resumo": "Integridade validada",
                "detalhes": detalhes
            }
        return {
            "status": "FALHA",
            "resumo": f"{erros_fisicos} falha(s) física(s) detectada(s)",
            "detalhes": detalhes
        }

    if codigo == 1:
        return {
            "status": "ATENÇÃO",
            "resumo": "Erro de alocação de memória",
            "detalhes": detalhes
        }

    return {
        "status": "FALHA",
        "resumo": f"Falha física ou erro inesperado (código {codigo})",
        "detalhes": detalhes
    }


def testar_disco():
    """Lê métricas S.M.A.R.T. e velocidade de leitura segura do disco principal."""
    print("[*] Iniciando diagnóstico de armazenamento...")
    disco_alvo = encontrar_disco_principal()

    if not disco_alvo:
        return {
            "status": "FALHA",
            "resumo": "Nenhum disco físico fixo detectado",
            "detalhes": ["Verifique cabos SATA/NVMe ou reconhecimento na BIOS."]
        }

    print(f"[*] Disco principal detetado: {disco_alvo}")
    detalhes = []
    alerta_smart = False
    ferramenta_ausente = False

    if shutil.which("smartctl"):
        codigo, saida, _ = executar_comando(f"smartctl -A {disco_alvo}", timeout=20)
        if codigo in (0, 2, 4):
            tem_dados = False
            for linha in saida.splitlines():
                if any(termo in linha for termo in [
                    "Temperature",
                    "Power_On_Hours",
                    "Reallocated_Sector",
                    "Available_Reserv",
                    "Percentage Used",
                    "Media and Data Integrity Errors"
                ]):
                    detalhes.append(linha.strip())
                    tem_dados = True
            if not tem_dados:
                detalhes.append("S.M.A.R.T. sem atributos listados neste dispositivo.")
        else:
            detalhes.append("[!] Falha ao ler atributos S.M.A.R.T.")
            alerta_smart = True
    else:
        detalhes.append("[!] smartctl não instalado.")
        ferramenta_ausente = True

    if shutil.which("hdparm"):
        cod_hp, out_hp, _ = executar_comando(f"hdparm -tT {disco_alvo}", timeout=30)
        if cod_hp == 0:
            for linha in out_hp.splitlines():
                if "Timing" in linha:
                    detalhes.append(linha.strip())

    if alerta_smart or ferramenta_ausente:
        return {
            "status": "ATENÇÃO",
            "resumo": f"{disco_alvo} detectado com alertas de leitura",
            "detalhes": detalhes
        }

    return {
        "status": "APROVADO",
        "resumo": f"{disco_alvo} saudável",
        "detalhes": detalhes
    }


def testar_placa_mae_bios():
    """Verifica informações de placa-mãe, BIOS e sincronia do relógio CMOS."""
    print("[*] Verificando placa-mãe, BIOS e relógio do sistema...")
    info = []

    if shutil.which("dmidecode"):
        cod_bb, out_bb, _ = executar_comando("dmidecode -t baseboard", timeout=10)
        if cod_bb == 0:
            for linha in out_bb.splitlines():
                s = linha.strip()
                if s.startswith(("Manufacturer:", "Product Name:", "Version:")):
                    info.append(f"Placa-Mãe - {s}")

        cod_bios, out_bios, _ = executar_comando("dmidecode -t bios", timeout=10)
        if cod_bios == 0:
            for linha in out_bios.splitlines():
                s = linha.strip()
                if s.startswith(("Vendor:", "Version:", "Release Date:")):
                    info.append(f"BIOS - {s}")

    if shutil.which("hwclock"):
        cod_hw, out_hw, _ = executar_comando("hwclock -r", timeout=10)
        if cod_hw == 0 and out_hw.strip():
            info.append(f"Relógio Hardware (CMOS): {out_hw.strip()}")

    if not info:
        return {
            "status": "ATENÇÃO",
            "resumo": "Informações DMI/BIOS indisponíveis",
            "detalhes": ["Execute com sudo e verifique se dmidecode está instalado."]
        }

    return {
        "status": "APROVADO",
        "resumo": "DMI e BIOS identificados",
        "detalhes": info[:8]
    }


def testar_bateria():
    """Verifica presença e capacidade/saúde de bateria (notebooks)."""
    print("[*] Verificando bateria...")
    if shutil.which("upower"):
        cod_dev, out_dev, _ = executar_comando("upower -e", timeout=10)
        if cod_dev == 0:
            baterias = [d.strip() for d in out_dev.splitlines() if "battery" in d.lower()]
            if baterias:
                bat = baterias[0]
                cod_info, out_info, _ = executar_comando(f"upower -i {bat}", timeout=10)
                if cod_info == 0:
                    dados = []
                    capacidade = None
                    for linha in out_info.splitlines():
                        s = linha.strip()
                        if any(s.startswith(k) for k in ("state:", "percentage:", "capacity:", "energy-full:", "energy-full-design:")):
                            dados.append(s)
                        if s.startswith("capacity:"):
                            match = re.search(r"([\d.,]+)", s)
                            if match:
                                capacidade = float(match.group(1).replace(",", "."))

                    if capacidade is not None and capacidade < 60.0:
                        return {
                            "status": "ATENÇÃO",
                            "resumo": f"Bateria desgastada ({capacidade:.1f}% de saúde)",
                            "detalhes": dados
                        }

                    return {
                        "status": "APROVADO",
                        "resumo": "Bateria funcional",
                        "detalhes": dados
                    }

    return {
        "status": "APROVADO",
        "resumo": "N/A (Desktop ou sem bateria conectada)",
        "detalhes": ["Nenhuma bateria interna detectada."]
    }


def testar_gpu():
    """Lista controladores de vídeo via lspci."""
    print("[*] Verificando GPU...")
    if not shutil.which("lspci"):
        return {
            "status": "ATENÇÃO",
            "resumo": "lspci não instalado",
            "detalhes": []
        }

    codigo, saida, _ = executar_comando("lspci | grep -iE 'vga|3d|display'", timeout=10)
    if codigo == 0 and saida.strip():
        gpus = [linha.strip() for linha in saida.splitlines()]
        return {
            "status": "APROVADO",
            "resumo": f"{len(gpus)} controlador(es) gráfico(s) detectado(s)",
            "detalhes": gpus[:4]
        }

    return {
        "status": "ATENÇÃO",
        "resumo": "Nenhuma GPU identificada via PCI",
        "detalhes": []
    }


def testar_rede():
    """Testa conectividade de rede via ping e verifica interfaces."""
    print("[*] Testando conectividade de rede...")
    detalhes = []

    if shutil.which("ip"):
        cod_ip, out_ip, _ = executar_comando("ip -br addr", timeout=10)
        if cod_ip == 0 and out_ip.strip():
            for linha in out_ip.splitlines():
                if "UP" in linha:
                    detalhes.append(f"Interface: {linha.strip()}")

    codigo, saida, _ = executar_comando("ping -c 3 -W 2 8.8.8.8", timeout=15)
    if codigo == 0:
        resumo_ping = ""
        for linha in saida.splitlines():
            if "packet loss" in linha or "rtt min/avg/max" in linha:
                resumo_ping += (" " if resumo_ping else "") + linha.strip()
        detalhes.append(f"Ping 8.8.8.8: {resumo_ping or 'OK'}")
        return {
            "status": "APROVADO",
            "resumo": "Conectividade ativa",
            "detalhes": detalhes
        }

    detalhes.append("Ping 8.8.8.8: Sem resposta / sem internet")
    return {
        "status": "ATENÇÃO",
        "resumo": "Sem acesso externo (rede offline)",
        "detalhes": detalhes
    }


def calcular_veredito_geral(resultados):
    """Determina o veredito global da máquina com base nos componentes testados."""
    statuses = [dados["status"] for dados in resultados.values()]
    qtd_aprovado = statuses.count("APROVADO")
    qtd_atencao = statuses.count("ATENÇÃO")
    qtd_falha = statuses.count("FALHA")

    if qtd_falha > 0:
        veredito = "FALHA"
        mensagem = "Hardware com defeito crítico identificado. Requer reparo/substituição."
    elif qtd_atencao > 0:
        veredito = "ATENÇÃO"
        mensagem = "Hardware funcional, mas apresenta alertas ou ferramentas pendentes."
    else:
        veredito = "APROVADO"
        mensagem = "Todos os componentes passaram nos testes de integridade."

    return {
        "veredito": veredito,
        "mensagem": mensagem,
        "aprovados": qtd_aprovado,
        "atencao": qtd_atencao,
        "falhas": qtd_falha
    }


def colorir_status(status, usar_cores):
    """Aplica cor ANSI ao status apenas se usar_cores=True."""
    if not usar_cores:
        return f"[{status}]"
    if status == "APROVADO":
        return f"{Cores.VERDE}{Cores.NEGRITO}[{status}]{Cores.RESET}"
    if status == "ATENÇÃO":
        return f"{Cores.AMARELO}{Cores.NEGRITO}[{status}]{Cores.RESET}"
    return f"{Cores.VERMELHO}{Cores.NEGRITO}[{status}]{Cores.RESET}"


def gerar_relatorio_formatado(resultados, agora, usar_cores=False):
    """Constrói o layout visual completo com resumo no topo e cards por componente."""
    largura = 76
    resumo_geral = calcular_veredito_geral(resultados)
    veredito_fmt = colorir_status(resumo_geral["veredito"], usar_cores)

    c_titulo = f"{Cores.CIANO}{Cores.NEGRITO}" if usar_cores else ""
    c_reset = Cores.RESET if usar_cores else ""

    linhas = []
    linhas.append("╔" + "═" * (largura - 2) + "╗")
    linhas.append(f"║{c_titulo}{'LAUDO TÉCNICO DE DIAGNÓSTICO DE HARDWARE'.center(largura - 2)}{c_reset}║")
    linhas.append(f"║{f'Data/Hora: {agora}'.center(largura - 2)}║")
    linhas.append("╠" + "═" * (largura - 2) + "╣")

    # Bloco de Resumo Final no Topo
    linhas.append(f"║  RESUMO FINAL DO DIAGNÓSTICO : {veredito_fmt}")
    linhas.append(f"║  Parecer Técnico             : {resumo_geral['mensagem']}")
    linhas.append(
        f"║  Contagem                    : "
        f"{resumo_geral['aprovados']} Aprovado(s) | "
        f"{resumo_geral['atencao']} Atenção | "
        f"{resumo_geral['falhas']} Falha(s)"
    )
    linhas.append("╚" + "═" * (largura - 2) + "╝")
    linhas.append("")

    # Cards detalhados por componente
    for componente, dados in resultados.items():
        st_fmt = colorir_status(dados["status"], usar_cores)
        cabecalho = f"┌─ [ {componente} ] "
        linhas.append(cabecalho + "─" * max(2, largura - len(cabecalho) - 1) + "┐")
        linhas.append(f"│ Status : {st_fmt} - {dados['resumo']}")
        if dados["detalhes"]:
            linhas.append("│ Métricas & Especificações:")
            for item in dados["detalhes"]:
                linhas.append(f"│   • {item}")
        linhas.append("└" + "─" * (largura - 2) + "┘")

    return "\n".join(linhas)


def exibir_laudo_final(resultados, agora):
    """Exibe o laudo formatado e colorido no terminal."""
    print("\n" + gerar_relatorio_formatado(resultados, agora, usar_cores=True))


def salvar_laudo_txt(resultados, agora, caminho_arquivo="laudo_diagnostico.txt"):
    """Salva o laudo limpo (sem códigos ANSI) em arquivo .txt."""
    try:
        conteudo = gerar_relatorio_formatado(resultados, agora, usar_cores=False)
        with open(caminho_arquivo, "w", encoding="utf-8") as arquivo:
            arquivo.write(conteudo + "\n")
        print(f"\n[*] Laudo técnico salvo com sucesso em: {caminho_arquivo}")
    except Exception as e:
        print(f"\n[!] Erro ao salvar o laudo no arquivo: {str(e)}")


def enviar_laudo_email(caminho_arquivo, email_destino, veredito_geral):
    """Lê o laudo salvo e envia como anexo para o e-mail inserido pelo utilizador."""
    if not email_destino or "@" not in email_destino:
        print("[!] Endereço de e-mail inválido. O envio foi ignorado.")
        return

    print(f"[*] A preparar o envio do laudo para {email_destino}...")

    # ==========================================================
    remetente = "seu_email_aqui@gmail.com"
    senha_app = "sua_senha_de_app_aqui"
    # ==========================================================

    try:
        mensagem = MIMEMultipart()
        mensagem['From'] = remetente
        mensagem['To'] = email_destino
        mensagem['Subject'] = f"[{veredito_geral}] Laudo de Diagnóstico de Hardware - USB"

        corpo = (
            f"Olá,\n\n"
            f"Segue em anexo o laudo técnico detalhado referente ao diagnóstico de hardware realizado na máquina.\n"
            f"Resultado Geral: {veredito_geral}\n\n"
            f"Cumprimentos,\n"
            f"SmartDiagnostic USB"
        )
        mensagem.attach(MIMEText(corpo, 'plain'))

        with open(caminho_arquivo, "r", encoding="utf-8") as f:
            anexo = MIMEText(f.read())
        anexo.add_header('Content-Disposition', 'attachment', filename="laudo_diagnostico.txt")
        mensagem.attach(anexo)

        contexto = ssl.create_default_context()
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=contexto) as servidor:
            servidor.login(remetente, senha_app)
            servidor.sendmail(remetente, email_destino, mensagem.as_string())

        print("[+] Sucesso! O laudo foi enviado por e-mail com sucesso.")

    except Exception as erro:
        print(f"[!] Erro crítico ao enviar o e-mail: {str(erro)}")


if __name__ == "__main__":
    print("=" * 76)
    print("INICIANDO SMARTDIAGNOSTIC - TESTADOR DE HARDWARE VIA LIVE USB".center(76))
    print("=" * 76)

    email_cliente = input("\n[?] Introduza o e-mail para receber o laudo (ou prima Enter para ignorar): ").strip()
    print("")

    dicionario_resultados = {
        "PLACA/BIOS": testar_placa_mae_bios(),
        "CPU": testar_cpu(),
        "RAM": testar_ram(),
        "DISCO": testar_disco(),
        "GPU": testar_gpu(),
        "BATERIA": testar_bateria(),
        "REDE": testar_rede(),
    }

    agora_str = datetime.datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    resumo_global = calcular_veredito_geral(dicionario_resultados)

    exibir_laudo_final(dicionario_resultados, agora_str)
    caminho_laudo = "/home/lubuntu/laudo_diagnostico.txt"
    salvar_laudo_txt(dicionario_resultados, agora_str, caminho_laudo)

    if email_cliente:
        enviar_laudo_email(caminho_laudo, email_cliente, resumo_global["veredito"])