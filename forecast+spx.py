# === BIBLIOTECAS ===
import pandas as pd
import math
from pyhive import presto
from datetime import datetime, timedelta
import pytz
import os
import time
import pyautogui
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import SessionNotCreatedException

# === CONFIGURAÇÕES GERAIS =====================================================

# --- Configurações banco de dados
PRESTO_USERNAME = 'aryane.silva'
PRESTO_PASSWORD = 'Z9Qm3vmNclSF'
PRESTO_SCHEMA = 'dev_brbi_opslgc'
PRESTO_HOST = 'us.presto-secure.data-infra.shopee.io'

# --- Configurações da Automação Web (Selenium) ---
SPX_URL = "https://spx.shopee.com.br/#/fm-pickup-point-management/list/pickupPoint"
CHROME_PATH = "C:/Program Files/Google/Chrome/Application/chrome.exe"
# O caminho para o perfil customizado do Chrome, para manter o login salvo
CUSTOM_PROFILE_DIR = "C:/Users/SPXBR25464/PyCharmMiscProject/chrome_profile_spx"
# Caminho base para salvar o arquivo gerado
DOWNLOADS_FOLDER = "C:/Users/SPXBR25464/Downloads"

# ==============================================================================
# === FUNÇÃO 1: GERAR ARQUIVO DE FORECAST ======================================
def gerar_arquivo_forecast():
    """
    Conecta ao Presto, executa as queries, processa os dados e gera o arquivo .xlsx.
    Retorna o caminho completo do arquivo gerado.
    """
    print("--- INICIANDO PARTE 1: GERAÇÃO DO ARQUIVO ---")

    conn = None  # Inicializa a variável de conexão
    try:
        # === Conexão Presto ===
        print("🔌 Conectando ao Presto...")
        conn = presto.connect(
            host=PRESTO_HOST,
            port=443,
            protocol='https',
            username=PRESTO_USERNAME,
            password=PRESTO_PASSWORD,
            catalog='hive',
            schema=PRESTO_SCHEMA,
            source=f'(50)-(brbi-adhoc)-({PRESTO_USERNAME})-(jdbc)-({PRESTO_USERNAME})-(USEast)'
        )
        print("✅ Conexão Presto bem-sucedida!")

        # === Buscar grass_date mais recente de cada tabela ===
        query_max_fcst = "SELECT MAX(CAST(grass_date AS DATE)) AS max_grass_date FROM dev_brbi_opslgc.sop_forecast_aurora_seller_pickup_with_sizes"
        query_max_plan = "SELECT MAX(CAST(grass_date AS DATE)) AS max_grass_date FROM brbi_opslgc.fm_planning_daily_v2"
        query_max_eng = "SELECT MAX(CAST(grass_date AS DATE)) AS max_grass_date FROM dev_brbi_opslgc.seller_eng_planning_wave_v3"

        grass_date_fcst = pd.read_sql(query_max_fcst, conn)['max_grass_date'].iloc[0]
        grass_date_plan = pd.read_sql(query_max_plan, conn)['max_grass_date'].iloc[0]
        grass_date_eng = pd.read_sql(query_max_eng, conn)['max_grass_date'].iloc[0]

        print(f"🌱 grass_date forecast: {grass_date_fcst}")
        print(f"🌱 grass_date planning: {grass_date_plan}")
        print(f"🌱 grass_date eng: {grass_date_eng}")

        # === Calcular datas úteis (20 dias a partir da próxima segunda) ===
        tz_sp = pytz.timezone("America/Sao_Paulo")
        agora_sp = datetime.now(tz_sp)
        inicio_semana_que_vem = agora_sp - timedelta(days=agora_sp.weekday()) + timedelta(weeks=1)

        dias_uteis = []
        data_atual = inicio_semana_que_vem
        while len(dias_uteis) < 20:
            if data_atual.weekday() < 5:
                dias_uteis.append(data_atual)
            data_atual += timedelta(days=1)

        datas_uteis_cte = ",\n".join([f"DATE '{d.strftime('%Y-%m-%d')}'" for d in dias_uteis])

        # === Query 1: Grade com datas dinâmicas ===
        print("⚙️ Executando Query 1: Grade...")
        query_grade = f"""
        WITH datas_uteis AS (SELECT * FROM (VALUES {datas_uteis_cte}) AS t(pickup_date)),
        sellers_forecast AS (
            SELECT DISTINCT CAST(pickup_point AS VARCHAR) AS pickup_point
            FROM dev_brbi_opslgc.sop_forecast_aurora_seller_pickup_with_sizes
            WHERE CAST(grass_date AS DATE) = DATE '{grass_date_fcst}'
        ),
        sellers_agendados AS (
            SELECT DISTINCT CAST(pup AS VARCHAR) AS pickup_point
            FROM brbi_opslgc.fm_planning_daily_v2
            WHERE CAST(grass_date AS DATE) = DATE '{grass_date_plan}'
        ),
        sellers_ativos AS (SELECT pickup_point FROM sellers_forecast UNION SELECT pickup_point FROM sellers_agendados),
        grade_completa AS (SELECT s.pickup_point, d.pickup_date FROM sellers_ativos s CROSS JOIN datas_uteis d)
        SELECT pickup_point AS shop_id, pickup_date FROM grade_completa
        WHERE CAST(pickup_point AS VARCHAR) NOT LIKE '%\\_%' ORDER BY shop_id, pickup_date
        """
        df_base = pd.read_sql(query_grade, conn)
        print("🗃️ Base carregada!")

        # === Query 2: Forecast ===
        print("⚙️ Executando Query 2: Forecast...")
        query_forecast = f"""
        SELECT CAST(pickup_point AS VARCHAR) AS shop_id, CAST(pickup_date AS DATE) AS pickup_date, forecast
        FROM dev_brbi_opslgc.sop_forecast_aurora_seller_pickup_with_sizes
        WHERE CAST(grass_date AS DATE) = DATE '{grass_date_fcst}' AND CAST(pickup_point AS VARCHAR) NOT LIKE '%\\_%'
        """
        df_forecast = pd.read_sql(query_forecast, conn)
        print("📦 Forecast carregado!")

        # === Query 3: ADR histórico e validação ===
        print("⚙️ Executando Query 3: ADR...")
        query_adr = f"""
        WITH sellers_forecast AS (
            SELECT DISTINCT CAST(pickup_point AS VARCHAR) AS shop_id
            FROM dev_brbi_opslgc.sop_forecast_aurora_seller_pickup_with_sizes
            WHERE CAST(grass_date AS DATE) = DATE '{grass_date_fcst}'
        ),
        sellers_agendados AS (
            SELECT DISTINCT CAST(pup AS VARCHAR) AS shop_id
            FROM brbi_opslgc.fm_planning_daily_v2
            WHERE CAST(grass_date AS DATE) = DATE '{grass_date_plan}'
        ),
        sellers_validos AS (SELECT shop_id FROM sellers_forecast UNION SELECT shop_id FROM sellers_agendados)
        SELECT CAST(shop_id AS VARCHAR) AS shop_id, adr_4w_l, spx_fmh_active
        FROM dev_brbi_opslgc.seller_eng_planning_wave_v3
        WHERE CAST(grass_date AS DATE) = DATE '{grass_date_eng}'
        AND wl_xd = '1' AND cover_spx_ativo = 'YES' AND cover_pudospx_ativo = 'YES'
        AND CAST(shop_id AS VARCHAR) NOT LIKE '%\\_%'
        AND CAST(shop_id AS VARCHAR) IN (SELECT shop_id FROM sellers_validos)
        """
        df_eng = pd.read_sql(query_adr, conn)
        print(f"🎲 Dados do planilhão carregados: {df_eng['shop_id'].nunique()} sellers únicos.")

        # === Query 4: Estações ===
        print("⚙️ Executando Query 4: Estações...")
        query_st = "SELECT station_code, id FROM spx_mart.dim_spx_station_br WHERE id IS NOT NULL"
        df_st = pd.read_sql(query_st, conn)
        print("🚉 Dados das estações carregados!")

        # === Processamento e Merge dos Dados ===
        print("🔄 Processando e unindo os dados...")
        df_eng_clean = df_eng[['shop_id', 'spx_fmh_active']].dropna().drop_duplicates(subset='shop_id')
        df_st_clean = df_st[['station_code', 'id']].dropna().drop_duplicates(subset='station_code')

        df_id = pd.merge(
            df_eng_clean, df_st_clean,
            left_on='spx_fmh_active', right_on='station_code', how='inner'
        )[['shop_id', 'id']].drop_duplicates(subset='shop_id')

        df = df_base.merge(df_forecast, on=['shop_id', 'pickup_date'], how='left')
        df = df.merge(df_eng[['shop_id', 'adr_4w_l']], on='shop_id', how='left')
        df = df.merge(df_id, on='shop_id', how='left')

        df['forecast_final'] = df['forecast'].fillna(df['adr_4w_l']).fillna(10)
        df['forecast_final'] = df['forecast_final'].apply(lambda x: max(round(x), 10))

        df = df[~df['shop_id'].astype(str).str.contains('_')]
        df = df[df['shop_id'].isin(df_base['shop_id'])]

        df_final = df[['id', 'shop_id', 'pickup_date', 'forecast_final']].copy()
        df_final = df_final.rename(columns={'forecast_final': 'Demanda'})
        df_final['pickup_date'] = pd.to_datetime(df_final['pickup_date']).dt.date

        print("📊 Processamento finalizado.")

        # === Exportar para Excel ===
        hoje = datetime.now().strftime('%Y-%m-%d_%H-%M')
        # Cria o nome do arquivo dinamicamente e junta com a pasta de downloads
        nome_arquivo = f"spx_forecast_upload_{hoje}.xlsx"
        caminho_completo = os.path.join(DOWNLOADS_FOLDER, nome_arquivo)

        max_linhas = 1_048_570  # Limite de linhas do Excel
        num_abas = math.ceil(len(df_final) / max_linhas)

        print(f"💾 Salvando arquivo em: {caminho_completo}")
        with pd.ExcelWriter(caminho_completo, engine='openpyxl') as writer:
            for i in range(num_abas):
                aba = f'forecast_{i + 1}'
                inicio = i * max_linhas
                fim = min((i + 1) * max_linhas, len(df_final))
                df_parcial = df_final.iloc[inicio:fim]
                df_parcial.to_excel(writer, sheet_name=aba, index=False)

        print(f"✅ Arquivo salvo com sucesso!")
        return caminho_completo

    except Exception as e:
        print(f"❌ Erro na geração do arquivo: {e}")
        return None
    finally:
        if conn:
            conn.close()
            print("🛑 Conexão Presto fechada.")


# === FUNÇÃO 2: ENVIAR ARQUIVO PARA O SPX ======================================

def enviar_arquivo_spx(caminho_do_arquivo):
    """
    Abre o navegador, navega até o SPX e faz o upload do arquivo especificado.
    """
    print("\n--- INICIANDO PARTE 2: UPLOAD DO ARQUIVO ---")

    driver = None  # Inicializa a variável do driver
    try:
        print("🚀 Acessando SPX...")
        options = webdriver.ChromeOptions()
        options.binary_location = CHROME_PATH
        os.makedirs(CUSTOM_PROFILE_DIR, exist_ok=True)
        options.add_argument(f"--user-data-dir={CUSTOM_PROFILE_DIR}")
        options.add_argument("--profile-directory=Default")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-extensions")
        options.add_argument("--disable-gpu")
        options.add_argument("--remote-debugging-port=9222")

        driver = webdriver.Chrome(options=options)
        wait = WebDriverWait(driver, 60)
        driver.get(SPX_URL)
        driver.maximize_window()

        print("⌛ Aguardando carregamento da página e login (se necessário)...")
        wait.until(EC.presence_of_element_located((By.XPATH, "//button[contains(., 'Ações em massa')]")))

        
        # O clique acima abre a janela de seleção de arquivo do sistema operacional.
        # Usamos pyautogui para interagir com ela.
        print(f"📤 Enviando arquivo: {caminho_do_arquivo}")
        time.sleep(5)  # Espera a janela de seleção de arquivo abrir completamente
        pyautogui.write(caminho_do_arquivo)
        time.sleep(1)
        pyautogui.press('enter')

        print("✅ Upload concluído com sucesso!")

        # Espera um tempo para você ver o resultado antes de fechar
        time.sleep(10)

    except SessionNotCreatedException as e:
        print("\n❌ Erro ao iniciar o Chrome.")
        print("   💡 Verifique se a versão do seu Chrome é compatível com o ChromeDriver.")
        print("   🔗 Baixe o driver correto aqui: https://googlechromelabs.github.io/chrome-for-testing/")
        print(f"   🧩 Erro técnico: {e.msg}")

    except Exception as ex:
        print(f"\n❌ A automação de upload falhou: {ex}")

    finally:
        if driver:
            driver.quit()
            print("🛑 Navegador fechado.")


# === EXECUÇÃO PRINCIPAL =======================================================
if __name__ == "__main__":
    print("🚀 Iniciando o processo de automação completa.")

    # Passo 1: Gera o arquivo e obtém o caminho dele
    caminho_arquivo = gerar_arquivo_forecast()

    # Passo 2: Se o arquivo foi gerado com sucesso, faz o upload
    if caminho_arquivo and os.path.exists(caminho_arquivo):
        enviar_arquivo_spx(caminho_arquivo)
    elif caminho_arquivo is None:
        print("🔴 O processo foi interrompido porque a geração do arquivo falhou.")
    else:
        print(f"🔴 Arquivo não encontrado em '{caminho_arquivo}'. O upload não pode continuar.")

    print("\n🎉 Processo finalizado!")