# Imports

import investpy as inv

import config as cfg

import numpy as np
import pandas as pd
import datetime as dt
import os
    
import plotly.graph_objects as go
from plotly.subplots import make_subplots


## Local FX Historical Data Pulling - Histdata.com
path = r"C:\Users\ayode\OneDrive\Documents\Seeking Alpha\data\FX\ASCII\M1"
assets = [folder for folder in os.listdir(path) if os.path.isdir(os.path.join(path, folder))]

years = [str(year) for year in range(2010, 2025)]
price_data = {}

for asset in assets:

    data_dir = os.path.join(path, asset.lower(), f"{asset.lower()}_{years[0]}_{years[-1]}.csv")
    combined_df = pd.read_csv(data_dir, sep=',')
    combined_df['datetime'] = pd.to_datetime(combined_df['datetime'], format='%Y-%m-%d %H:%M:%S')
    price_data[asset] = combined_df

## Local BTC Historical Data Pulling - Binance
data_dir = path = r"C:\Users\ayode\OneDrive\Documents\Seeking Alpha\data\Crypto\BTCUSD_1m\BTCUSD_1m_Binance.csv"
btcusd = pd.read_csv(data_dir, sep=',')
btcusd['datetime'] = pd.to_datetime(btcusd['Open time'], format='%Y-%m-%d %H:%M:%S')
btcusd.insert(0, 'datetime', btcusd.pop('datetime'))
btcusd.drop(['Open time', 'Close time', 'Quote asset volume', 'Number of trades', 'Taker buy base asset volume', 'Taker buy quote asset volume', 'Ignore'], axis=1, inplace=True) # only interested in ohlcv for now

# rename open time to datetime, Open to open, High to high, Low to low, Close to close, Volume to volume for consistency
btcusd.rename(columns={'Open': 'open', 'High': 'high', 'Low': 'low', 'Close': 'close', 'Volume': 'volume'}, inplace=True)
price_data['btcusd'] = btcusd

print("Price data loaded for assets:", list(price_data.keys()))


# Definition of Calendar events parameters
tz = "GMT"
countries = None
ctry = ["united states"]
impx = ['low', 'medium', 'high']

fro = f'01/01/{years[0]}'
to = f'31/12/{years[-1]}'


## Calendar Events Data Processing
# pull events from local save
evts_path = r"C:\Users\ayode\OneDrive\Documents\Seeking Alpha\data\EVTS"


events = pd.read_csv(os.path.join(evts_path, f"economic_calendar_{fro.replace('/', '-')}_to_{to.replace('/', '-')}.csv"))

# remove events without importance field, importance = None
events.drop('id', axis=1, inplace=True)

# drop rows with Tentative times
events.drop(events[events['time'] == 'Tentative'].index, inplace=True)

events_verbal = events[events["importance"].isna()]
events_numeric = events[events['importance'].notna()]

#remove rows where actual, previous, and forecast are None - speeches, independence days, holidays, etc.
events_numeric = events_numeric.dropna(subset=['actual', 'previous', 'forecast'], how='all')

# remove extra dating info from event names
events_numeric['event'] = events_numeric['event'].str.rsplit('(', n=1).str[0].str.strip()

if ctry is not None:
    events_numeric = events_numeric[events_numeric['zone'].isin(ctry)]

# convert date and time columns to datetime
events_numeric['date'] = pd.to_datetime(events_numeric['date'], format='%d/%m/%Y')
events_numeric['time'] = pd.to_datetime(events_numeric['time'], format='%H:%M').dt.time

# combine date and time columns to create a datetime column
events_numeric.insert(0, 'datetime', pd.to_datetime(events_numeric['date'].dt.strftime('%d/%m/%Y') + ' ' + events_numeric['time'].astype(str), format='%d/%m/%Y %H:%M:%S'))

# convert actual, previous, forecast to numeric data types
for release in ['actual', 'previous', 'forecast']:
    events_numeric[release] = events_numeric[release].str.replace(',', '').str.replace('%', '').str.replace('K', '000').str.replace('M', '000000').str.replace('B', '000000000')
    events_numeric[release] = pd.to_numeric(events_numeric[release], errors='coerce')

print(f"Events data loaded and processed from {fro} to {to}.")

# split to separate dfs according to importance
events_high = events_numeric[events_numeric['importance'] == 'high']
events_medium = events_numeric[events_numeric['importance'] == 'medium']
events_low = events_numeric[events_numeric['importance'] == 'low']

# factor out high impact news
events_high_dict = {}

# factor out numeric events
events_numeric_dict = {}

# for each unique event in events_high, create a dataframe and store in a dictionary
for event in events_high['event'].unique():
    event_df = events_high[events_high['event'] == event].copy()
    event_df.reset_index(drop=True, inplace=True)
    events_high_dict[event] = event_df

# for each unique event in events_numeric, create a dataframe and store in a dictionary
for event in events_numeric['event'].unique():
    event_df = events_numeric[events_numeric['event'] == event].copy()
    event_df.reset_index(drop=True, inplace=True)
    events_numeric_dict[event] = event_df

# for each event i want to know how often actual beats or misses forecast output - Event: 30-Year Bond Auction | Beats: 1 | Misses: 1 | Total: 180 | Beat %: 0.56% | Miss %: 0.56% | Beats + Misses: 2 | Beats + Misses %: 1.11. for each
for event in sorted(list(events_numeric_dict.keys())):
    eoi = events_numeric_dict[event].copy()
    eoi['diff'] = eoi['actual'] - eoi['forecast']
    eoi['abs_diff'] = eoi['diff'].abs()
    eoi['surp%'] = (eoi['diff'] / eoi['forecast']) * 100
    beats = eoi[eoi['diff'] > 0].shape[0]
    misses = eoi[eoi['diff'] < 0].shape[0]
    total = eoi.shape[0]
    print(f"Event: {event} | Beats: {beats} | Misses: {misses} | Total: {total} | Beat %: {beats/total*100:.2f}% | Miss %: {misses/total*100:.2f}% | Beats + Misses: {beats + misses} | Beats + Misses %: {(beats+misses)/total*100:.2f}")

## Define asset and event of interest
#event_of_interest = 'ADP Nonfarm Employment Change' #ctry_list[2]
event_of_interest = input(f"Available events are: {list(events_numeric_dict.keys())}. What event do you want to analyse?")
#asset = 'btcusd'#'eurusd'
asset = input(f"Available assets are: {list(price_data.keys())}. What asset do you want to analyse?")
sliding_window = 4 # number of events to include in rolling stats

eoi = events_numeric_dict[event_of_interest].copy()
aoi = price_data[asset].copy()

# cut eoi to only include dates within aoi datetime range
eoi = eoi[(eoi['datetime'] >= aoi['datetime'].min()) & (eoi['datetime'] <= aoi['datetime'].max())].reset_index(drop=True)

# Event Surpise Calculations
eoi['diff'] = eoi['actual'] - eoi['forecast']
eoi['abs_diff'] = eoi['diff'].abs()
eoi['surp%'] = (eoi['diff'] / eoi['forecast']) * 100
# eoi['rolling_mean_diff'] = eoi['diff'].rolling(window=sliding_window).mean()
# eoi['rolling_std_diff'] = eoi['diff'].rolling(window=sliding_window).std()


## Event Impact Analysis on Asset Price
windows = [1, 5, 15, 30, 60, 1440, 10080] # number of minutes after event to analyze 1min - 60 min, 1 day - 7days

# everytime there is an event, calculate absolute and percentage change in asset price after each window, append to eoi dataframe as eoi_abs_{window} and eoi_pct_{window}
for window in windows:
    eoi[f'eoi_abs_{window}_mins_before'] = np.nan
    eoi[f'eoi_pct_{window}_mins_before'] = np.nan
    eoi[f'eoi_abs_{window}_mins_after'] = np.nan
    eoi[f'eoi_pct_{window}_mins_after'] = np.nan
    
    for idx, event_time in enumerate(eoi['datetime']):
        # Price before event
        past_time = event_time - pd.Timedelta(minutes=window)
        past_prices = aoi[aoi['datetime'] <= past_time]
        if not past_prices.empty:
            past_price = past_prices.iloc[-1]['close']
            event_price_row = aoi[aoi['datetime'] <= event_time].iloc[-1]
            event_price = event_price_row['close']
            abs_change_before = event_price - past_price
            pct_change_before = (abs_change_before / past_price) * 100
            eoi.at[idx, f'eoi_abs_{window}_mins_before'] = abs_change_before
            eoi.at[idx, f'eoi_pct_{window}_mins_before'] = pct_change_before
        
        # Price after event
        target_time = event_time + pd.Timedelta(minutes=window)
        future_prices = aoi[aoi['datetime'] >= target_time]
        if not future_prices.empty:
            future_price = future_prices.iloc[0]['close']
            event_price_row = aoi[aoi['datetime'] <= event_time].iloc[-1]
            event_price = event_price_row['close']
            abs_change_after = future_price - event_price
            pct_change_after = (abs_change_after / event_price) * 100
            eoi.at[idx, f'eoi_abs_{window}_mins_after'] = abs_change_after
            eoi.at[idx, f'eoi_pct_{window}_mins_after'] = pct_change_after

# figure
fig = make_subplots(rows=4, cols=1, shared_xaxes=True, vertical_spacing=0.1,
                    subplot_titles=(f"{event_of_interest} Actual vs Forecast", 
                                    "Asset Price", 
                                    "Movement Before Event", 
                                    "Movement After Event"), specs=[[{"secondary_y": True}], [{"secondary_y": True}], [{"secondary_y": False}], [{"secondary_y": False}]])

# Actual vs Forecast
fig.add_trace(go.Scatter(x=eoi['datetime'], y=eoi['actual'], mode='lines+markers', name='Actual', fillcolor='red', legendgroup='group1'), row=1, col=1)
fig.add_trace(go.Scatter(x=eoi['datetime'], y=eoi['forecast'], mode='lines+markers', name='Forecast (Analysts)', fillcolor='blue', legendgroup='group1'), row=1, col=1)

fig.update_yaxes(title_text="Value", row=1, col=1)


# Difference
fig.add_trace(go.Bar(x=eoi['datetime'], y=eoi['diff'], name='Difference', yaxis='y1', opacity=0.25, zorder=1, legendgroup='group1'), secondary_y=True, row=1, col=1)
fig.update_yaxes(title_text="Difference", row=1, col=1)

# Currency Pair to Analyse
fig.add_trace(go.Candlestick(x=aoi['datetime'],
                             open=aoi['open'], high=aoi['high'], low=aoi['low'], close=aoi['close'],
                             name='GBP/USD'), row=2, col=1)

# Movement Post Event - Grouped bars with different colors
colors = ["#b41f1f", "#0effa3", '#2ca02c', '#d62728', '#9467bd', "#8c4b4b", "#e37777"]

for idx, window in enumerate(windows):
    fig.add_trace(go.Bar(x=eoi['datetime'], 
                        y=eoi[f'eoi_pct_{window}_mins_before'], 
                        name=f'{window}-min % Change',
                        marker_color=colors[idx % len(colors)],
                        opacity=0.8, 
                        legendgroup='group3'), row=3, col=1)
    
    fig.add_trace(go.Bar(x=eoi['datetime'], 
                        y=eoi[f'eoi_pct_{window}_mins_after'], 
                        name=f'{window}-min % Change',
                        marker_color=colors[idx % len(colors)],
                        opacity=0.8, 
                        legendgroup   ='group3'), row=4, col=1)
    
# everytime there is an event, add vertical dashed line
for event_time in eoi['datetime']:
    fig.add_vline(x=event_time, line_width=1, line_dash="dash", line_color="gray", row=1, col=1, opacity=0.5)
    fig.add_vline(x=event_time, line_width=1, line_dash="dash", line_color="gray", row=2, col=1, opacity=0.5)
    fig.add_vline(x=event_time, line_width=1, line_dash="dash", line_color="gray", row=3, col=1, opacity=0.5) 
    fig.add_vline(x=event_time, line_width=1, line_dash="dash", line_color="gray", row=4, col=1, opacity=0.5) 


fig.update_yaxes(title_text="% Change", row=3, col=1)
fig.update_layout(height=1000, width=1200, title_text=f"{event_of_interest} Economic Event Impact Analysis", barmode='group')
fig.update_xaxes(rangeslider=dict(visible=False), row=2, col=1)
fig.show()