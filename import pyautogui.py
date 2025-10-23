# === Automação de Upload SPX ===

# 1. Inicia o Chrome com perfil customizado
options = webdriver.ChromeOptions()
options.binary_location = CHROME_PATH
options.add_argument(f"user-data-dir={CUSTOM_PROFILE_DIR}")
driver = webdriver.Chrome(options=options)


driver.get("https://spx.shopee.com.br/#/fm-pickup-point-management/list/pickupPoint")
wait = WebDriverWait(driver, 20)

# 2. Sequência de cliques ordenada
# Exemplo: acessar página, abrir modal, clicar upload

try:
    # botão 1: Acessar Ações em Massa
    wait.until(EC.element_to_be_clickable(
        (By.XPATH, "//button[contains(., 'Ações em massa')]"
))
    ).click()
    time.sleep(2)

    # botão 2: Acessando Atualização em Massa de Previsão ADO
    wait.until(EC.element_to_be_clickable(
        (By.XPATH, "//div[@class='ssc-dropdown-item' and normalize-space(text())='Atualização em Massa da Previsão ADO']"))
    ).click()
    time.sleep(2)

except Exception as e:
    print(f"Erro durante sequência de cliques: {e}")

# 3. Abre seletor de arquivo e usa PyAutoGUI

# 1. Escreve o diretório na barra superior
pyautogui.click(x=745, y=102)  # coordenadas da barra superior
time.sleep(3)
pyautogui.write(DOWNLOADS_FOLDER)
pyautogui.press('enter')
time.sleep(0.5)

# 2. Escreve o nome do arquivo na barra inferior
pyautogui.click(x=512, y=631)  # coordenadas da barra inferior
pyautogui.write(nome_arquivo_1)
pyautogui.press('enter')

# 4. Aguarda upload finalizar
time.sleep(10)
print("✅ Upload concluído com sucesso.")
