# Apple Trader • iPhone 16e & Ejecución Real Alpaca (`/v2/orders`) v10.1

Actualización crítica que conecta el ciclo autónomo del bot directamente con `POST https://paper-api.alpaca.markets/v2/orders` (y `https://api.alpaca.markets/v2/orders` en modo LIVE), eliminando las órdenes ficticias locales en cuentas Alpaca y mostrando en la pestaña **Info** las órdenes reales verificadas directamente desde la API de Alpaca.
