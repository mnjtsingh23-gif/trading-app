from flask import Flask, render_template_string, request, jsonify
from flask_socketio import SocketIO, emit
import yfinance as yf
import pandas as pd
import numpy as np
import threading
import time
import requests
import json

app = Flask(__name__)
app.config['SECRET_KEY'] = 'secret!'
socketio = SocketIO(app, cors_allowed_origins="*")

# US Stocks
US_STOCKS = ['AAPL', 'MSFT', 'GOOGL', 'AMZN', 'TSLA', 'META', 'NVDA', 'NFLX', 'AMD', 'INTC']

# Auto-fetch Indian stocks from NSE
def fetch_nse_stocks_from_api():
    """Fetch NSE stocks using free API"""
    stocks = []
    stock_names = {}
    
    try:
        # Method 1: Use NSE's free API (most reliable)
        url = "https://www.nseindia.com/api/equity-stockIndices?index=NIFTY%2050"
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'application/json'
        }
        
        # First get cookies (NSE requires this)
        session = requests.Session()
        session.get('https://www.nseindia.com', headers=headers)
        
        # Now fetch data
        response = session.get(url, headers=headers)
        
        if response.status_code == 200:
            data = response.json()
            for item in data.get('data', []):
                symbol = item.get('symbol', '')
                if symbol:
                    stocks.append(f"{symbol}.NS")
                    stock_names[f"{symbol}.NS"] = symbol
            print(f"✅ Fetched {len(stocks)} stocks from NIFTY 50")
        
        # If NIFTY 50 fails, use predefined list
        if not stocks:
            raise Exception("API failed")
            
    except Exception as e:
        print(f"⚠️ Auto-fetch failed: {e}")
        print("📋 Using predefined NIFTY 50 stocks")
        # Predefined NIFTY 50 stocks (always works)
        stocks = [
            'RELIANCE.NS', 'TCS.NS', 'HDFCBANK.NS', 'INFY.NS', 'ICICIBANK.NS',
            'HINDUNILVR.NS', 'SBIN.NS', 'BHARTIARTL.NS', 'KOTAKBANK.NS', 'WIPRO.NS',
            'ITC.NS', 'AXISBANK.NS', 'MARUTI.NS', 'SUNPHARMA.NS', 'TITAN.NS',
            'BAJFINANCE.NS', 'ADANIPORTS.NS', 'NTPC.NS', 'ONGC.NS', 'POWERGRID.NS',
            'ULTRACEMCO.NS', 'HCLTECH.NS', 'ASIANPAINT.NS', 'NESTLEIND.NS', 'BRITANNIA.NS',
            'GRASIM.NS', 'JSWSTEEL.NS', 'TECHM.NS', 'COALINDIA.NS', 'EICHERMOT.NS'
        ]
        for s in stocks:
            stock_names[s] = s.replace('.NS', '')
    
    return stocks, stock_names

# Alternative: Fetch ALL NSE stocks (slower but complete)
def fetch_all_nse_stocks():
    """Fetch all NSE stocks (use with caution - may be slow)"""
    stocks = []
    stock_names = {}
    
    try:
        # Using NSE's master list
        url = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
        response = requests.get(url)
        
        if response.status_code == 200:
            lines = response.text.split('\n')
            for line in lines[1:]:  # Skip header
                parts = line.split(',')
                if len(parts) > 0 and parts[0]:
                    symbol = parts[0].strip()
                    if symbol and symbol != 'SYMBOL':
                        stocks.append(f"{symbol}.NS")
                        stock_names[f"{symbol}.NS"] = symbol
                        
                        # Limit to 200 for performance
                        if len(stocks) >= 200:
                            break
            print(f"✅ Fetched {len(stocks)} stocks from NSE")
        else:
            raise Exception("Could not fetch master list")
            
    except Exception as e:
        print(f"⚠️ Could not fetch all stocks: {e}")
        # Return None to indicate we should use NIFTY 50 instead
        return None, None
    
    return stocks, stock_names

# Fetch stocks on startup
print("📊 Fetching Indian stocks from NSE...")
INDIAN_STOCKS, INDIAN_NAMES = fetch_nse_stocks_from_api()

# Optional: For more stocks, uncomment below (slower)
# all_stocks, all_names = fetch_all_nse_stocks()
# if all_stocks:
#     INDIAN_STOCKS = all_stocks
#     INDIAN_NAMES = all_names

print(f"✅ Loaded {len(INDIAN_STOCKS)} Indian stocks")

current_market = 'US'

HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Trading Platform - Auto Stocks</title>
    <script src="https://cdn.socket.io/4.5.4/socket.io.min.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/chartjs-chart-financial"></script>
    <style>
        body { font-family: Arial; margin: 20px; background: #1e1e1e; color: #ddd; }
        h1 { color: #4CAF50; }
        .container { max-width: 1400px; margin: auto; }
        .card { background: #2d2d2d; padding: 20px; margin: 10px; border-radius: 10px; }
        .chart-container { height: 500px; margin: 20px 0; }
        .market-buttons { display: flex; gap: 10px; margin: 20px 0; }
        .market-btn { background: #3d3d3d; color: white; padding: 10px 20px; border: none; cursor: pointer; border-radius: 5px; font-size: 16px; }
        .market-btn.active { background: #4CAF50; }
        .search-container { margin: 20px 0; display: flex; gap: 10px; }
        .search-input { flex: 1; padding: 10px; background: #3d3d3d; border: 1px solid #555; color: white; border-radius: 5px; font-size: 16px; }
        .stock-buttons { display: flex; flex-wrap: wrap; gap: 8px; margin: 20px 0; max-height: 200px; overflow-y: auto; padding: 10px; background: #252525; border-radius: 5px; }
        .stock-btn { background: #3d3d3d; color: white; padding: 8px 15px; border: none; cursor: pointer; border-radius: 4px; font-size: 13px; }
        .stock-btn:hover { background: #4CAF50; }
        .stock-btn.active { background: #4CAF50; }
        .bullish { color: #4CAF50; }
        .bearish { color: #ff6b6b; }
        .signal-buy { background: #4CAF50; color: white; padding: 5px 10px; border-radius: 5px; display: inline-block; }
        .signal-sell { background: #ff6b6b; color: white; padding: 5px 10px; border-radius: 5px; display: inline-block; }
        .signal-neutral { background: #ffc107; color: black; padding: 5px 10px; border-radius: 5px; display: inline-block; }
        table { width: 100%; border-collapse: collapse; margin-top: 20px; }
        th, td { padding: 10px; text-align: left; border-bottom: 1px solid #444; }
        .live-badge { background: #ff4444; color: white; padding: 5px 10px; border-radius: 5px; animation: blink 1s infinite; font-size: 12px; }
        @keyframes blink { 50% { opacity: 0.5; } }
        .signals-container { display: flex; gap: 20px; margin-top: 20px; }
        .signal-card { flex: 1; background: #3d3d3d; padding: 15px; border-radius: 10px; }
        .price-up { animation: flashGreen 0.5s; }
        .price-down { animation: flashRed 0.5s; }
        @keyframes flashGreen { 0% { background-color: #4CAF50; } 100% { background-color: transparent; } }
        @keyframes flashRed { 0% { background-color: #ff6b6b; } 100% { background-color: transparent; } }
        .stock-count { color: #4CAF50; font-size: 14px; margin-left: 10px; }
        .refresh-btn { background: #2196F3; color: white; padding: 8px 16px; border: none; cursor: pointer; border-radius: 5px; margin-left: 10px; }
        .refresh-btn:hover { background: #1976D2; }
        .loading { text-align: center; padding: 20px; color: #888; }
    </style>
</head>
<body>
    <div class="container">
        <h1>📊 Trading Platform <span class="live-badge">AUTO STOCKS</span></h1>
        
        <div class="market-buttons">
            <button class="market-btn" id="usBtn" onclick="switchMarket('US')">🇺🇸 US Markets (NYSE/NASDAQ)</button>
            <button class="market-btn" id="inBtn" onclick="switchMarket('IN')">🇮🇳 Indian Markets (NIFTY 50)</button>
        </div>
        
        <div class="search-container">
            <input type="text" id="searchInput" class="search-input" placeholder="🔍 Search stock by name or symbol..." onkeyup="filterStocks()">
            <button class="refresh-btn" onclick="refreshData()">🔄 Refresh Prices</button>
        </div>
        
        <div class="card">
            <h2>📈 Stock Charts <span id="stockCount" class="stock-count"></span></h2>
            <div class="stock-buttons" id="stockButtons">
                <div class="loading">Loading stocks...</div>
            </div>
            <div class="chart-container">
                <canvas id="candlestickChart"></canvas>
            </div>
            <div id="signals" class="signals-container"></div>
        </div>
        
        <div class="card">
            <h2>🚀 Real-Time Market Movers</h2>
            <table id="stockTable">
                <thead>
                    <tr><th>Symbol</th><th>Company</th><th>Price</th><th>Change</th><th>Signal</th><th>RSI</th><th>Chart</th></tr>
                </thead>
                <tbody id="stockTableBody">
                    <tr><td colspan="7" class="loading">Loading market data...</td></tr>
                </tbody>
            </table>
        </div>
    </div>
    
    <script>
        var socket = io();
        var chart = null;
        var currentSymbol = '';
        var currentMarket = 'US';
        var allStocks = [];
        var filteredStocks = [];
        var previousPrices = {};
        
        function switchMarket(market) {
            currentMarket = market;
            document.getElementById('usBtn').classList.remove('active');
            document.getElementById('inBtn').classList.remove('active');
            if (market === 'US') {
                document.getElementById('usBtn').classList.add('active');
            } else {
                document.getElementById('inBtn').classList.add('active');
            }
            
            document.getElementById('stockButtons').innerHTML = '<div class="loading">Loading stocks...</div>';
            
            fetch(`/get-stocks?market=${market}`)
                .then(response => response.json())
                .then(data => {
                    allStocks = data.stocks;
                    filteredStocks = [...allStocks];
                    document.getElementById('stockCount').innerHTML = `(${allStocks.length} stocks available)`;
                    loadStockButtons();
                    if (allStocks.length > 0) {
                        loadChart(allStocks[0].symbol);
                    }
                })
                .catch(error => {
                    console.error('Error:', error);
                    document.getElementById('stockButtons').innerHTML = '<div class="loading">Error loading stocks. Please refresh.</div>';
                });
        }
        
        function filterStocks() {
            const searchTerm = document.getElementById('searchInput').value.toLowerCase();
            filteredStocks = allStocks.filter(stock => 
                stock.symbol.toLowerCase().includes(searchTerm) || 
                stock.name.toLowerCase().includes(searchTerm)
            );
            loadStockButtons();
        }
        
        function loadStockButtons() {
            var container = document.getElementById('stockButtons');
            container.innerHTML = '';
            
            if (filteredStocks.length === 0) {
                container.innerHTML = '<div class="loading">No stocks found</div>';
                return;
            }
            
            var displayStocks = filteredStocks.slice(0, 50);
            
            for (var i = 0; i < displayStocks.length; i++) {
                var stock = displayStocks[i];
                var btn = document.createElement('button');
                var displayName = currentMarket === 'IN' ? stock.name : stock.symbol;
                if (displayName.length > 15) displayName = displayName.substring(0, 12) + '...';
                btn.textContent = displayName;
                btn.title = stock.name;
                btn.className = 'stock-btn';
                if (stock.symbol === currentSymbol) btn.classList.add('active');
                btn.onclick = (function(s) { return function() { loadChart(s); }; })(stock.symbol);
                container.appendChild(btn);
            }
            
            if (filteredStocks.length > 50) {
                var moreBtn = document.createElement('button');
                moreBtn.textContent = `+ ${filteredStocks.length - 50} more...`;
                moreBtn.className = 'stock-btn';
                moreBtn.style.background = '#555';
                moreBtn.style.cursor = 'default';
                container.appendChild(moreBtn);
            }
        }
        
        function refreshData() {
            switchMarket(currentMarket);
        }
        
        async function loadChart(symbol) {
            currentSymbol = symbol;
            
            document.querySelectorAll('.stock-btn').forEach(function(btn) {
                btn.classList.remove('active');
                if (btn.textContent.includes(symbol.split('.')[0])) btn.classList.add('active');
            });
            
            try {
                const response = await fetch(`/chart-data?symbol=${symbol}&period=30d&market=${currentMarket}`);
                const data = await response.json();
                
                if (data.error) {
                    console.error(data.error);
                    return;
                }
                
                if (chart) chart.destroy();
                
                const ctx = document.getElementById('candlestickChart').getContext('2d');
                chart = new Chart(ctx, {
                    type: 'candlestick',
                    data: { datasets: [{ label: symbol, data: data.candles, borderColor: '#4CAF50' }] },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: { tooltip: { callbacks: { label: function(context) {
                            const item = context.raw;
                            return ['Open: ' + data.currency + item.o, 'High: ' + data.currency + item.h, 'Low: ' + data.currency + item.l, 'Close: ' + data.currency + item.c];
                        } } } }
                    }
                });
                
                displaySignals(data.signals, data.currency);
            } catch (error) {
                console.error('Chart error:', error);
            }
        }
        
        function displaySignals(signals, currency) {
            var container = document.getElementById('signals');
            container.innerHTML = `
                <div class="signal-card"><h3>📊 RSI (14)</h3><p class="${signals.rsi > 70 ? 'bearish' : (signals.rsi < 30 ? 'bullish' : 'neutral')}" style="font-size: 28px; font-weight: bold;">${signals.rsi}</p><p>${signals.rsi > 70 ? '🟢 Overbought - Consider SELL' : (signals.rsi < 30 ? '🔴 Oversold - Consider BUY' : '⚪ Neutral zone')}</p></div>
                <div class="signal-card"><h3>📈 Moving Averages</h3><p>MA20: ${currency}${signals.ma20}</p><p>MA50: ${currency}${signals.ma50}</p><p>Trend: ${signals.ma_trend}</p><p>Recommendation: <span class="${signals.recommendation === 'BUY' ? 'signal-buy' : (signals.recommendation === 'SELL' ? 'signal-sell' : 'signal-neutral')}" style="padding: 8px 15px; font-size: 16px;">${signals.recommendation}</span></p></div>
                <div class="signal-card"><h3>🎯 Trading Signal</h3><p>${signals.trading_signal}</p><p>Confidence: <strong>${signals.confidence}</strong></p></div>
            `;
        }
        
        socket.on('market_update', function(data) {
            if (data.market === currentMarket) {
                updateStockTable(data.stocks, data.currency);
            }
        });
        
        function updateStockTable(stocks, currency) {
            var tbody = document.getElementById('stockTableBody');
            tbody.innerHTML = '';
            
            var displayStocks = stocks.slice(0, 20);
            
            displayStocks.forEach(function(stock) {
                var row = tbody.insertRow();
                var changeClass = stock.change_pct >= 0 ? 'bullish' : 'bearish';
                var signalClass = stock.signal === 'BUY' ? 'signal-buy' : (stock.signal === 'SELL' ? 'signal-sell' : 'signal-neutral');
                
                row.insertCell(0).innerHTML = stock.symbol_display;
                row.insertCell(1).innerHTML = stock.name.length > 20 ? stock.name.substring(0, 17) + '...' : stock.name;
                
                var priceCell = row.insertCell(2);
                priceCell.innerHTML = currency + stock.price;
                if (previousPrices[stock.symbol]) {
                    if (stock.price > previousPrices[stock.symbol]) {
                        priceCell.className = 'price-up';
                        setTimeout(() => priceCell.className = '', 500);
                    } else if (stock.price < previousPrices[stock.symbol]) {
                        priceCell.className = 'price-down';
                        setTimeout(() => priceCell.className = '', 500);
                    }
                }
                previousPrices[stock.symbol] = stock.price;
                
                row.insertCell(3).innerHTML = (stock.change_pct >= 0 ? '+' : '') + stock.change_pct + '%';
                row.insertCell(3).className = changeClass;
                row.insertCell(4).innerHTML = `<span class="${signalClass}">${stock.signal}</span>`;
                row.insertCell(5).innerHTML = stock.rsi;
                row.insertCell(6).innerHTML = `<button onclick="loadChart('${stock.symbol}')" style="background: #4CAF50; border: none; padding: 5px 12px; cursor: pointer; border-radius: 3px;">📊 Chart</button>`;
            });
        }
        
        // Start with US market
        switchMarket('US');
        
        // Auto-refresh chart every 30 seconds
        setInterval(() => { if (currentSymbol) loadChart(currentSymbol); }, 30000);
    </script>
</body>
</html>
"""

def calculate_technical_indicators(df):
    """Calculate RSI, Moving Averages and generate signals"""
    delta = df['Close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    current_rsi = round(rsi.iloc[-1], 2) if not pd.isna(rsi.iloc[-1]) else 50
    
    ma20 = df['Close'].rolling(window=20).mean().iloc[-1]
    ma50 = df['Close'].rolling(window=50).mean().iloc[-1]
    current_price = df['Close'].iloc[-1]
    
    if pd.isna(ma20) or pd.isna(ma50):
        ma20, ma50 = current_price, current_price
        ma_trend = "Insufficient data"
    else:
        ma_trend = "Bullish (MA20 > MA50)" if ma20 > ma50 else "Bearish (MA20 < MA50)"
    
    if current_rsi < 30 and current_price > ma20:
        recommendation, trading_signal, confidence = "BUY", "🔴 Oversold with bullish crossover - STRONG BUY", "HIGH"
    elif current_rsi > 70 and current_price < ma20:
        recommendation, trading_signal, confidence = "SELL", "🟢 Overbought with bearish crossover - STRONG SELL", "HIGH"
    elif current_rsi < 40:
        recommendation, trading_signal, confidence = "BUY", "Approaching oversold - Consider BUY", "MEDIUM"
    elif current_rsi > 60:
        recommendation, trading_signal, confidence = "SELL", "Approaching overbought - Consider SELL", "MEDIUM"
    else:
        recommendation, trading_signal, confidence = "HOLD", "Neutral zone - No clear signal", "LOW"
    
    return {
        'rsi': current_rsi,
        'ma20': round(ma20, 2),
        'ma50': round(ma50, 2),
        'ma_trend': ma_trend,
        'recommendation': recommendation,
        'trading_signal': trading_signal,
        'confidence': confidence
    }

@app.route('/')
def home():
    return render_template_string(HTML_TEMPLATE)

@app.route('/get-stocks')
def get_stocks():
    market = request.args.get('market', 'US')
    if market == 'US':
        stocks = [{'symbol': s, 'name': s, 'display': s} for s in US_STOCKS]
    else:
        stocks = [{'symbol': s, 'name': INDIAN_NAMES.get(s, s.replace('.NS', '')), 'display': s.replace('.NS', '')} for s in INDIAN_STOCKS]
    return jsonify({'stocks': stocks, 'market': market, 'count': len(stocks)})

@app.route('/chart-data')
def chart_data():
    symbol = request.args.get('symbol', 'AAPL')
    period = request.args.get('period', '30d')
    market = request.args.get('market', 'US')
    
    try:
        stock = yf.Ticker(symbol)
        df = stock.history(period=period)
        
        if df.empty:
            return jsonify({'error': 'No data available'})
        
        candles = []
        for index, row in df.iterrows():
            candles.append({
                'x': index.strftime('%Y-%m-%d'),
                'o': round(row['Open'], 2),
                'h': round(row['High'], 2),
                'l': round(row['Low'], 2),
                'c': round(row['Close'], 2)
            })
        
        signals = calculate_technical_indicators(df)
        currency = '₹' if market == 'IN' else '$'
        
        return jsonify({'candles': candles, 'signals': signals, 'symbol': symbol, 'currency': currency})
    except Exception as e:
        return jsonify({'error': str(e)})

def get_stock_data_with_signals(symbol, market='US'):
    try:
        stock = yf.Ticker(symbol)
        hist = stock.history(period='30d')
        
        if len(hist) >= 2:
            prev_close = hist['Close'][-2]
            curr_close = hist['Close'][-1]
            change_pct = ((curr_close - prev_close) / prev_close) * 100
            signals = calculate_technical_indicators(hist)
            
            symbol_display = symbol.replace('.NS', '') if market == 'IN' else symbol
            name = INDIAN_NAMES.get(symbol, symbol_display) if market == 'IN' else symbol_display
            
            return {
                'symbol': symbol,
                'symbol_display': symbol_display,
                'name': name[:30],
                'price': round(curr_close, 2),
                'change_pct': round(change_pct, 2),
                'volume': int(hist['Volume'][-1]),
                'rsi': signals['rsi'],
                'signal': signals['recommendation']
            }
    except Exception as e:
        return None
    return None

def background_updater():
    while True:
        try:
            # Update US market
            us_stocks = []
            for s in US_STOCKS:
                data = get_stock_data_with_signals(s, 'US')
                if data:
                    us_stocks.append(data)
            socketio.emit('market_update', {'stocks': us_stocks, 'market': 'US', 'currency': '$'})
            
            # Update Indian market
            if INDIAN_STOCKS:
                in_stocks = []
                for s in INDIAN_STOCKS[:30]:  # Limit to 30 for performance
                    data = get_stock_data_with_signals(s, 'IN')
                    if data:
                        in_stocks.append(data)
                socketio.emit('market_update', {'stocks': in_stocks, 'market': 'IN', 'currency': '₹'})
            
            time.sleep(5)
        except Exception as e:
            print(f"Background error: {e}")
            time.sleep(5)

if __name__ == '__main__':
    print("=" * 60)
    print("📊 TRADING PLATFORM - AUTO STOCKS")
    print("=" * 60)
    print(f"✅ US Stocks: {len(US_STOCKS)}")
    print(f"✅ Indian Stocks: {len(INDIAN_STOCKS)}")
    print("\n🚀 Starting server...")
    print("=" * 60)
    
    # For production on Render
    port = int(os.environ.get('PORT', 5000))
    
    thread = threading.Thread(target=background_updater)
    thread.daemon = True
    thread.start()
    
    socketio.run(app, debug=False, host='0.0.0.0', port=port, allow_unsafe_werkzeug=True)
EOF
