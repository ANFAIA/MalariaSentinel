"""Spike F-1: pytest + Selenium contra tauri-driver, bajo Xvfb, dentro del contenedor."""
import os
import subprocess
import time
from urllib.request import urlopen

import pytest
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

APP = os.environ["MINIMAL_APP_BIN"]


@pytest.fixture(scope="module")
def driver():
    proc = subprocess.Popen(["tauri-driver"])
    try:
        for _ in range(50):
            try:
                urlopen("http://127.0.0.1:4444/status", timeout=1)
                break
            except Exception:
                time.sleep(0.2)
        opts = webdriver.ChromeOptions()  # solo un contenedor de capacidades W3C
        opts.set_capability("browserName", "wry")
        opts.set_capability("tauri:options", {"application": APP})
        d = webdriver.Remote(command_executor="http://127.0.0.1:4444", options=opts)
        try:
            yield d
        finally:
            d.quit()
    finally:
        proc.terminate()


def test_reads_aria_and_clicks(driver):
    day = driver.find_element(By.CSS_SELECTOR, "[aria-live='polite'][data-day]")
    assert day.get_attribute("data-day") == "0"

    grid = driver.find_element(By.CSS_SELECTOR, "[role='grid']")
    cells = grid.find_elements(By.CSS_SELECTOR, "[data-row][data-col]")
    assert len(cells) == 9
    assert {(c.get_attribute("data-row"), c.get_attribute("data-col")) for c in cells} == {
        (str(r), str(c)) for r in range(3) for c in range(3)}

    driver.find_element(By.CSS_SELECTOR, "button[aria-label='Avanzar un dia']").click()
    WebDriverWait(driver, 5).until(lambda _: day.get_attribute("data-day") == "1")
