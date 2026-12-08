import os
import pandas as pd
import duckdb
import plotly.express as px
import plotly.utils
from github import Github, Auth
from datetime import datetime
import json

# Set GITHUB_TOKEN as a Windows environment variable; it is not stored in this file.
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
GITHUB_REPO = "BRC-Market-Intel/interactive-visuals"
GITHUB_USERNAME = "BRC-Market-Intel"

name = "AsimDeyBRC"
path = "C:/Users/" + name + "/OneDrive - British Retail Consortium/Insight - Data/Data Tracker/"
SPM_DB = ("C:/Users/" + name + "/OneDrive - British Retail Consortium/Insight - Products/Monitors/"
          "SPI - Shop Price Index/1. Data/SPI Data (all including Master)/spm_db.duckdb")

# Read RSM, FFM, CSM and WEEKS from the workbook (SPM now comes from spm_db.duckdb)
brc_data = pd.read_excel(path + "BRC_DATA.xlsx", 
                         sheet_name=["RSM", "FFM", "CSM", "WEEKS"])

def read_spm(db_path):
    """SPM YoY % (All Items, Food, Non-Food), worked out from the index levels in spm_db.duckdb."""
    series = {"uk.index.na.na.all.mth": "All Items",
              "uk.index.na.na.food.mth": "Food",
              "uk.index.na.na.nonfood.mth": "Non-Food"}
    try:
        con = duckdb.connect(db_path, read_only=True)
    except duckdb.IOException:
        raise SystemExit("spm_db.duckdb is open somewhere else - close it there, then run this again.")
    try:
        idx = con.execute("SELECT month, name, value FROM data.observations WHERE name IN (?, ?, ?)",
                          list(series)).df()
    finally:
        con.close()
    idx = idx.pivot(index="month", columns="name", values="value").rename(columns=series)
    idx.index = pd.to_datetime(idx.index)
    idx = idx.sort_index()
    # YoY against the same month a year earlier (matched by date, so a missing month gives a gap, not a wrong figure)
    yoy = (idx / idx.shift(12, freq="MS") - 1) * 100
    yoy = yoy.dropna(how="all").reindex(columns=["All Items", "Food", "Non-Food"])
    return yoy.rename_axis("Date").reset_index()

rsm_df = brc_data["RSM"].copy()
spm_df = read_spm(SPM_DB)
ffm_df = brc_data["FFM"].copy()
weeks_df = brc_data["WEEKS"].copy()

# Read and transpose CSM data (dates in first row, variables in subsequent rows)
csm_raw = pd.read_excel(path + "BRC_DATA.xlsx", sheet_name="CSM", header=None)
csm_df = csm_raw.T
csm_df.columns = csm_df.iloc[0]
csm_df = csm_df[1:].reset_index(drop=True)
csm_df.columns = ['Date'] + list(csm_df.columns[1:])
# Convert Date column to datetime
csm_df['Date'] = pd.to_datetime(csm_df['Date'])
# Convert other columns to numeric
for col in csm_df.columns[1:]:
    csm_df[col] = pd.to_numeric(csm_df[col], errors='coerce')

# Ensure weeks_df Month column is datetime
weeks_df['Month'] = pd.to_datetime(weeks_df['Month'])

def calculate_weighted_aggregates(df, weeks_df, frequency='monthly', value_columns=None):
    """
    Calculate weighted averages based on frequency
    frequency: 'monthly', 'quarterly', or 'annual'
    value_columns: list of column names to aggregate (excludes 'Date')
    Only includes complete periods (full quarters with 3 months, full years with 12 months)
    """
    if frequency == 'monthly':
        # Round and convert date to period string for x-axis
        result = df.copy()
        num_cols = result.select_dtypes('number').columns
        result[num_cols] = result[num_cols].round(2)
        result['Date'] = pd.to_datetime(result['Date']).dt.to_period('M').astype(str)
        # Add hover_text column for display as "Jan 2025"
        result['hover_text'] = pd.to_datetime(result['Date']).dt.strftime('%b %Y')
        return result
    
    # Create a copy and ensure Date is datetime
    df_copy = df.copy()
    df_copy['Date'] = pd.to_datetime(df_copy['Date'])
    
    # Merge with weeks data
    df_merged = df_copy.merge(weeks_df, left_on=df_copy['Date'].dt.to_period('M').dt.to_timestamp(), 
                              right_on=weeks_df['Month'].dt.to_period('M').dt.to_timestamp(), 
                              how='left')
    
    if value_columns is None:
        value_columns = [col for col in df.columns if col != 'Date']
    
    if frequency == 'quarterly':
        # Add quarter column
        df_merged['Quarter'] = df_merged['Date'].dt.to_period('Q')
        
        # Group by quarter and calculate weighted average
        grouped = df_merged.groupby('Quarter')
        
        result_data = []
        for quarter, group in grouped:
            # Only include complete quarters (3 months)
            if len(group) == 3:
                total_weeks = group['Weeks'].sum()
                # Convert quarter to last month of quarter for x-axis (YYYY-MM format)
                quarter_end_month = quarter.to_timestamp(freq='Q').strftime('%Y-%m')
                # Create hover text as "Mar 2025" format
                hover_text = quarter.to_timestamp(freq='Q').strftime('%b %Y')
                row = {'Date': quarter_end_month, 'hover_text': hover_text}
                
                for col in value_columns:
                    row[col] = round((group[col] * group['Weeks']).sum() / total_weeks, 2)
                
                result_data.append(row)
        
        result = pd.DataFrame(result_data)
        
    elif frequency == 'annual':
        # Add year column
        df_merged['Year'] = df_merged['Date'].dt.year
        
        # Group by year and calculate weighted average
        grouped = df_merged.groupby('Year')
        
        result_data = []
        for year, group in grouped:
            # Only include complete years (12 months)
            if len(group) == 12:
                total_weeks = group['Weeks'].sum()
                row = {'Date': str(year), 'hover_text': str(year)}
                
                for col in value_columns:
                    row[col] = round((group[col] * group['Weeks']).sum() / total_weeks, 2)
                
                result_data.append(row)
        
        result = pd.DataFrame(result_data)
    
    return result

# Generate all three frequency versions for each dataset
frequencies = ['monthly', 'quarterly', 'annual']

# RSM data
rsm_monthly = calculate_weighted_aggregates(rsm_df, weeks_df, 'monthly', ['Total', 'Food', 'Non-Food'])
rsm_quarterly = calculate_weighted_aggregates(rsm_df, weeks_df, 'quarterly', ['Total', 'Food', 'Non-Food'])
rsm_annual = calculate_weighted_aggregates(rsm_df, weeks_df, 'annual', ['Total', 'Food', 'Non-Food'])

# SPM data
spm_monthly = calculate_weighted_aggregates(spm_df, weeks_df, 'monthly', ['All Items', 'Food', 'Non-Food'])
spm_quarterly = calculate_weighted_aggregates(spm_df, weeks_df, 'quarterly', ['All Items', 'Food', 'Non-Food'])
spm_annual = calculate_weighted_aggregates(spm_df, weeks_df, 'annual', ['All Items', 'Food', 'Non-Food'])

# FFM data
ffm_monthly = calculate_weighted_aggregates(ffm_df, weeks_df, 'monthly', ['Total Retail', 'High Streets', 'Retail Parks', 'Shopping Centres'])
ffm_quarterly = calculate_weighted_aggregates(ffm_df, weeks_df, 'quarterly', ['Total Retail', 'High Streets', 'Retail Parks', 'Shopping Centres'])
ffm_annual = calculate_weighted_aggregates(ffm_df, weeks_df, 'annual', ['Total Retail', 'High Streets', 'Retail Parks', 'Shopping Centres'])

# CSM data - get all column names except 'Date'
csm_columns = [col for col in csm_df.columns if col != 'Date']
csm_monthly = calculate_weighted_aggregates(csm_df, weeks_df, 'monthly', csm_columns)
csm_quarterly = calculate_weighted_aggregates(csm_df, weeks_df, 'quarterly', csm_columns)
csm_annual = calculate_weighted_aggregates(csm_df, weeks_df, 'annual', csm_columns)

hovertemplate = 'Date: %{text}<br>Value: %{y:.1f}%'
hovertemplate_csm = 'Date: %{text}<br>Value: %{y:.0f}'

def create_figure(df, y_columns, colors, title):
    """Create a plotly figure with consistent styling"""
    fig = px.line(df, x='Date', y=y_columns, 
                  color_discrete_sequence=colors, 
                  labels={'variable': ''})

    for trace in fig.data:
        # Use hover_text if available, otherwise fall back to Date
        trace.text = df['hover_text'].tolist() if 'hover_text' in df.columns else df['Date'].tolist()
        trace.hovertemplate = hovertemplate
        
    fig.update_xaxes(title_text=None)
    fig.update_yaxes(title_text='Year Percentage Change (%)')

    return fig

def apply_layout(fig, source_text):
    """Apply consistent layout to all figures"""
    fig.update_layout(
        font=dict(family="Lato", size=16),
        annotations=[dict(x=0.01, y=-0.25, text=source_text, 
                          showarrow=False, xref="paper", yref="paper", xanchor="left", yanchor="bottom")],
        xaxis=dict(showgrid=False, gridcolor='rgba(0,0,0,0.1)'),
        yaxis=dict(showgrid=True, gridcolor='rgba(0,0,0,0.1)', side='right'),
        plot_bgcolor='rgba(255, 255, 255, 0)',
        legend=dict(orientation='h', y=1.15, x=0.0),
        margin=dict(l=60, r=60, t=40, b=115)
    )
    return fig

# Create all figures
rsm_colors = ['#262262','#92278F', '#00BBCE']
spm_colors = ['#262262','#92278F', '#00BBCE']
ffm_colors = ['#262262','#92278F', '#00BBCE', '#6D7378']
# CSM colors - using BRC palette (8 colors from build your own)
csm_colors = ['#92278F', '#00BBCE', '#262262', '#630460', '#FFD400', '#F06793', '#8CC747']

# RSM figures
rsm_monthly_fig = apply_layout(create_figure(rsm_monthly, ['Total', 'Food', 'Non-Food'], rsm_colors, 'RSM Monthly'), 
                                'Source: British Retail Consortium - KPMG')
rsm_quarterly_fig = apply_layout(create_figure(rsm_quarterly, ['Total', 'Food', 'Non-Food'], rsm_colors, 'RSM Quarterly'), 
                                  'Source: British Retail Consortium - KPMG')
rsm_annual_fig = apply_layout(create_figure(rsm_annual, ['Total', 'Food', 'Non-Food'], rsm_colors, 'RSM Annual'), 
                               'Source: British Retail Consortium - KPMG')

# SPM figures
spm_monthly_fig = apply_layout(create_figure(spm_monthly, ['All Items', 'Food', 'Non-Food'], spm_colors, 'SPM Monthly'), 
                                'Source: British Retail Consortium - NIQ')
spm_quarterly_fig = apply_layout(create_figure(spm_quarterly, ['All Items', 'Food', 'Non-Food'], spm_colors, 'SPM Quarterly'), 
                                  'Source: British Retail Consortium - NIQ')
spm_annual_fig = apply_layout(create_figure(spm_annual, ['All Items', 'Food', 'Non-Food'], spm_colors, 'SPM Annual'), 
                               'Source: British Retail Consortium - NIQ')

# FFM figures
ffm_monthly_fig = apply_layout(create_figure(ffm_monthly, ['Total Retail', 'High Streets', 'Retail Parks', 'Shopping Centres'], ffm_colors, 'FFM Monthly'), 
                               'Source: British Retail Consortium - Sensormatic Solutions')
ffm_quarterly_fig = apply_layout(create_figure(ffm_quarterly, ['Total Retail', 'High Streets', 'Retail Parks', 'Shopping Centres'], ffm_colors, 'FFM Quarterly'), 
                                 'Source: British Retail Consortium - Sensormatic Solutions')
ffm_annual_fig = apply_layout(create_figure(ffm_annual, ['Total Retail', 'High Streets', 'Retail Parks', 'Shopping Centres'], ffm_colors, 'FFM Annual'), 
                              'Source: British Retail Consortium - Sensormatic Solutions')

# CSM figures - default to 3 series, rest available in legend
csm_default_series = ['Expectations of the UK economy (next 3 months)', 
                      'Expectations of personal finances (next 3 months)', 
                      'Plans for retail spending (next 3 months)']

csm_monthly_fig = create_figure(csm_monthly, csm_columns, csm_colors, 'CSM Monthly')
csm_monthly_fig.update_yaxes(title_text='Net Balance')
# Update hover template for CSM (no percentage, whole numbers)
for trace in csm_monthly_fig.data:
    trace.hovertemplate = hovertemplate_csm
csm_monthly_fig.update_layout(
    font=dict(family="Lato", size=16),
    annotations=[dict(x=0.01, y=-0.25, text='Source: British Retail Consortium - Opinium', 
                      showarrow=False, xref="paper", yref="paper", xanchor="left", yanchor="bottom")],
    xaxis=dict(showgrid=False, gridcolor='rgba(0,0,0,0.1)'),
    yaxis=dict(showgrid=True, gridcolor='rgba(0,0,0,0.1)', side='right'),
    plot_bgcolor='rgba(255, 255, 255, 0)',
    legend=dict(orientation='h', y=1.15, x=0.0),
    margin=dict(l=60, r=60, t=40, b=115)
)

csm_quarterly_fig = create_figure(csm_quarterly, csm_columns, csm_colors, 'CSM Quarterly')
csm_quarterly_fig.update_yaxes(title_text='Net Balance')
# Update hover template for CSM (no percentage, whole numbers)
for trace in csm_quarterly_fig.data:
    trace.hovertemplate = hovertemplate_csm
csm_quarterly_fig.update_layout(
    font=dict(family="Lato", size=16),
    annotations=[dict(x=0.01, y=-0.25, text='Source: British Retail Consortium - Opinium', 
                      showarrow=False, xref="paper", yref="paper", xanchor="left", yanchor="bottom")],
    xaxis=dict(showgrid=False, gridcolor='rgba(0,0,0,0.1)'),
    yaxis=dict(showgrid=True, gridcolor='rgba(0,0,0,0.1)', side='right'),
    plot_bgcolor='rgba(255, 255, 255, 0)',
    legend=dict(orientation='h', y=1.15, x=0.0),
    margin=dict(l=60, r=60, t=40, b=115)
)

csm_annual_fig = create_figure(csm_annual, csm_columns, csm_colors, 'CSM Annual')
csm_annual_fig.update_yaxes(title_text='Net Balance')
# Update hover template for CSM (no percentage, whole numbers)
for trace in csm_annual_fig.data:
    trace.hovertemplate = hovertemplate_csm
csm_annual_fig.update_layout(
    font=dict(family="Lato", size=16),
    annotations=[dict(x=0.01, y=-0.25, text='Source: British Retail Consortium - Opinium', 
                      showarrow=False, xref="paper", yref="paper", xanchor="left", yanchor="bottom")],
    xaxis=dict(showgrid=False, gridcolor='rgba(0,0,0,0.1)'),
    yaxis=dict(showgrid=True, gridcolor='rgba(0,0,0,0.1)', side='right'),
    plot_bgcolor='rgba(255, 255, 255, 0)',
    legend=dict(orientation='h', y=1.15, x=0.0),
    margin=dict(l=60, r=60, t=40, b=115)
)

# Set default visible traces for CSM (only show 3 default series)
for fig in [csm_monthly_fig, csm_quarterly_fig, csm_annual_fig]:
    for trace in fig.data:
        if trace.name not in csm_default_series:
            trace.visible = 'legendonly'

def fig_to_dict(fig):
    return {
        'data': json.loads(json.dumps(fig.data, cls=plotly.utils.PlotlyJSONEncoder)),
        'layout': json.loads(json.dumps(fig.layout, cls=plotly.utils.PlotlyJSONEncoder))
    }

def create_tabbed_html(rsm_figs, spm_figs, csm_figs, ffm_figs):
    """
    Create HTML with monitor dropdown and frequency selector
    rsm_figs, spm_figs, csm_figs, ffm_figs: dictionaries with keys 'monthly', 'quarterly', 'annual'
    """
    # Convert all figures to dictionaries
    rsm_dicts = {freq: fig_to_dict(fig) for freq, fig in rsm_figs.items()}
    spm_dicts = {freq: fig_to_dict(fig) for freq, fig in spm_figs.items()}
    csm_dicts = {freq: fig_to_dict(fig) for freq, fig in csm_figs.items()}
    ffm_dicts = {freq: fig_to_dict(fig) for freq, fig in ffm_figs.items()}
    
    html_content = """<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <link href="https://fonts.googleapis.com/css2?family=Lato:wght@300;400;500;700&display=swap" rel="stylesheet">
    <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
    <script src="https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js"></script>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: 'Lato', sans-serif;
            background: white;
            overflow-x: hidden;
            margin: 0;
            padding: 0;
            height: 100vh;
            display: flex;
            flex-direction: column;
        }
        
        .tab-container {
            width: 100%;
            max-width: 100%;
            flex: 1;
            display: flex;
            flex-direction: column;
            min-height: 0;
        }
        
        .frequency-selector {
            padding: 8px 20px;
            background: #f8f8f8;
            border-bottom: 1px solid #e0e0e0;
            display: flex;
            align-items: center;
            gap: 25px;
        }
        
        .selector-group {
            display: flex;
            align-items: center;
            gap: 15px;
        }
        
        .date-range-group {
            display: flex;
            align-items: center;
            gap: 15px;
            min-width: 280px;
        }
        
        .date-range-group label {
            font-size: 13px;
            white-space: nowrap;
        }
        
        .date-range-controls {
            display: flex;
            flex-direction: column;
            flex: 1;
        }
        
        .date-range-group .dual-range-slider {
            width: 100%;
            height: 25px;
            margin: 0 0 2px 0;
        }
        
        .date-range-group .date-labels {
            width: 100%;
            margin-top: 0;
        }
        
        .frequency-selector label {
            font-weight: 500;
            color: #262262;
            font-size: 13px;
        }
        
        .frequency-selector select {
            padding: 6px 12px;
            border: 2px solid #e0e0e0;
            border-radius: 4px;
            font-family: 'Lato', sans-serif;
            font-size: 13px;
            background: white;
            cursor: pointer;
            color: #262262;
            font-weight: 500;
            transition: border-color 0.3s ease;
        }
        
        .frequency-selector select:hover {
            border-color: #262262;
        }
        
        .frequency-selector select:focus {
            outline: none;
            border-color: #262262;
        }
        
        .frequency-selector select.blue-sel {
            background-color: #e6f7fa;
            border-color: #00BBCE;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='8'%3E%3Cpath d='M0 0l6 8 6-8z' fill='%2300BBCE'/%3E%3C/svg%3E");
            background-repeat: no-repeat;
            background-position: right 8px center;
            padding-right: 28px;
            color: #262262;
            font-weight: 600;
            -webkit-appearance: none;
            -moz-appearance: none;
            appearance: none;
        }
        
        .frequency-selector select.blue-sel:hover,
        .frequency-selector select.blue-sel:focus {
            border-color: #00BBCE;
        }
        
        .chart-type-toggle {
            display: flex;
            border: 2px solid #e0e0e0;
            border-radius: 4px;
            overflow: hidden;
            background: white;
        }
        
        .chart-type-button {
            padding: 6px 12px;
            border: none;
            background: white;
            cursor: pointer;
            font-family: 'Lato', sans-serif;
            font-size: 13px;
            font-weight: 500;
            color: #666;
            transition: all 0.3s ease;
            border-right: 1px solid #e0e0e0;
        }
        
        .chart-type-button:last-child {
            border-right: none;
        }
        
        .chart-type-button:hover {
            background: #f5f5f5;
            color: #262262;
        }
        
        .chart-type-button.active {
            background: #262262;
            color: white;
        }
        
        .export-button {
            margin-left: auto;
            padding: 6px 16px;
            background: #8CC747;
            color: white;
            border: none;
            border-radius: 4px;
            cursor: pointer;
            font-family: 'Lato', sans-serif;
            font-size: 13px;
            font-weight: 500;
            transition: all 0.3s ease;
        }
        
        .export-button:hover {
            background: #7AB63A;
        }
        
        .view-questions-button {
            padding: 6px 16px;
            background: #92278F;
            color: white;
            border: none;
            border-radius: 4px;
            cursor: pointer;
            font-family: 'Lato', sans-serif;
            font-size: 13px;
            font-weight: 500;
            transition: all 0.3s ease;
            margin-left: 10px;
            display: none;
        }
        
        .view-questions-button:hover {
            background: #7A1F77;
        }
        
        .view-questions-button.visible {
            display: inline-block;
        }
        
        .questions-modal {
            display: none;
            position: fixed;
            z-index: 1000;
            left: 0;
            top: 0;
            width: 100%;
            height: 100%;
            background-color: rgba(0,0,0,0.5);
            overflow: auto;
        }
        
        .questions-modal.active {
            display: block;
        }
        
        .questions-modal-content {
            background-color: white;
            margin: 5% auto;
            padding: 30px;
            border-radius: 8px;
            width: 80%;
            max-width: 700px;
            box-shadow: 0 4px 20px rgba(0,0,0,0.2);
            position: relative;
        }
        
        .questions-modal-close {
            position: absolute;
            right: 20px;
            top: 20px;
            font-size: 28px;
            font-weight: bold;
            color: #666;
            cursor: pointer;
            transition: color 0.3s ease;
        }
        
        .questions-modal-close:hover {
            color: #262262;
        }
        
        .questions-modal h2 {
            color: #262262;
            margin: 0 0 20px 0;
            font-size: 24px;
        }
        
        .question-item {
            margin-bottom: 20px;
            padding-bottom: 20px;
            border-bottom: 1px solid #e0e0e0;
        }
        
        .question-item:last-child {
            border-bottom: none;
            margin-bottom: 0;
            padding-bottom: 0;
        }
        
        .question-title {
            font-weight: 600;
            color: #262262;
            margin-bottom: 8px;
            font-size: 15px;
        }
        
        .question-text {
            color: #666;
            line-height: 1.6;
            font-size: 14px;
        }
        
        .custom-chart-builder {
            display: flex;
            gap: 20px;
            padding: 0;
            flex: 1;
            min-height: 0;
        }
        
        .series-selector {
            width: 280px;
            background: #f8f8f8;
            padding: 15px;
            border-radius: 8px;
            overflow-y: auto;
            max-height: 550px;
        }
        
        .series-selector h3 {
            margin: 0 0 12px 0;
            color: #262262;
            font-size: 16px;
            font-weight: 600;
        }
        
        .series-group {
            margin-bottom: 15px;
        }
        
        .series-group-title {
            font-weight: 600;
            color: #262262;
            margin-bottom: 6px;
            font-size: 14px;
        }
        
        .series-checkbox {
            display: flex;
            align-items: center;
            margin: 6px 0;
            cursor: pointer;
        }
        
        .series-checkbox input[type="checkbox"] {
            margin-right: 8px;
            cursor: pointer;
            width: 16px;
            height: 16px;
        }
        
        .series-checkbox label {
            cursor: pointer;
            font-size: 14px;
            color: #333;
        }
        
        .series-checkbox input[type="checkbox"]:disabled + label {
            color: #999;
            cursor: not-allowed;
        }
        
        .selection-counter {
            margin-top: 12px;
            padding: 8px;
            background: white;
            border-radius: 4px;
            text-align: center;
            font-size: 13px;
            color: #666;
        }
        
        .selection-counter.max {
            background: #fff3cd;
            color: #856404;
            font-weight: 500;
        }
        
        .date-range-container {
            margin-top: 20px;
            padding: 15px;
            background: white;
            border-radius: 4px;
        }
        
        .date-range-container h4 {
            margin: 0 0 10px 0;
            font-size: 14px;
            color: #262262;
        }
        
        .dual-range-slider {
            position: relative;
            width: 100%;
            height: 25px;
            margin: 20px 0 10px 0;
        }
        
        .dual-range-slider input[type="range"] {
            position: absolute;
            width: 100%;
            height: 5px;
            background: transparent;
            pointer-events: none;
            -webkit-appearance: none;
        }
        
        .dual-range-slider input[type="range"]::-webkit-slider-thumb {
            pointer-events: all;
            width: 14px;
            height: 14px;
            border-radius: 50%;
            border: 2px solid #262262;
            background: white;
            cursor: pointer;
            -webkit-appearance: none;
        }
        
        .dual-range-slider input[type="range"]::-moz-range-thumb {
            pointer-events: all;
            width: 14px;
            height: 14px;
            border-radius: 50%;
            border: 2px solid #262262;
            background: white;
            cursor: pointer;
        }
        
        .slider-track {
            position: absolute;
            width: 100%;
            height: 5px;
            background: #e0e0e0;
            border-radius: 3px;
            top: 50%;
            transform: translateY(-50%);
        }
        
        .slider-range {
            position: absolute;
            height: 5px;
            background: #262262;
            border-radius: 3px;
            top: 50%;
            transform: translateY(-50%);
        }
        
        .date-labels {
            display: flex;
            justify-content: space-between;
            font-size: 12px;
            color: #666;
            margin-top: 5px;
        }
        
        .custom-chart-display {
            flex: 1;
            display: flex;
            flex-direction: column;
        }
        
        .custom-chart-placeholder {
            flex: 1;
            display: flex;
            align-items: center;
            justify-content: center;
            color: #999;
            font-size: 16px;
            text-align: center;
            padding: 40px;
        }
        
        .tab-content {
            width: 100%;
            background: white;
            display: none;
            flex: 1;
            flex-direction: column;
            min-height: 0;
        }
        
        .tab-content.active {
            display: flex;
        }
        
        .chart-container {
            width: 100%;
            flex: 1;
            min-height: 0;
            max-height: 650px;
            padding-bottom: 50px;
        }
        
        @media (max-width: 768px) {
            .frequency-selector {
                flex-wrap: wrap;
                gap: 10px;
            }
        }
    </style>
</head>
<body>
    <div class="tab-container">
        <div class="frequency-selector">
            <div class="selector-group">
                <label for="monitor-select">Monitor:</label>
                <select id="monitor-select" class="blue-sel" onchange="changeMonitor(this.value)">
                    <option value="retail-sales" selected>Retail Sales</option>
                    <option value="shop-prices">Shop Prices</option>
                    <option value="consumer-sentiment">Consumer Sentiment</option>
                    <option value="footfall">Footfall</option>
                    <option value="custom-chart">Build Your Own</option>
                </select>
            </div>
            
            <div class="selector-group">
                <label for="frequency-select">Frequency:</label>
                <select id="frequency-select" onchange="changeFrequency(this.value)">
                    <option value="monthly" selected>Monthly</option>
                    <option value="quarterly">Quarterly</option>
                    <option value="annual">Annual</option>
                </select>
            </div>
            
            <div class="selector-group">
                <label>Chart Type:</label>
                <div class="chart-type-toggle">
                    <button class="chart-type-button active" onclick="changeChartType('line')">Line</button>
                    <button class="chart-type-button" onclick="changeChartType('bar')">Bar</button>
                </div>
            </div>
            
            <div class="selector-group date-range-group" id="top-date-range-group">
                <label>Date Range:</label>
                <div class="date-range-controls">
                    <div class="dual-range-slider">
                        <div class="slider-track"></div>
                        <div class="slider-range" id="top-slider-range"></div>
                        <input type="range" id="top-range-min" min="0" max="100" value="0" oninput="updateTopDateRange()">
                        <input type="range" id="top-range-max" min="0" max="100" value="100" oninput="updateTopDateRange()">
                    </div>
                    <div class="date-labels">
                        <span id="top-date-start-label"></span>
                        <span id="top-date-end-label"></span>
                    </div>
                </div>
            </div>
            
            <button class="view-questions-button" id="view-questions-btn" onclick="openQuestionsModal()">
                <span style="margin-right: 5px;">ℹ️</span> Sentiment Qs
            </button>
            <button class="export-button" onclick="exportToExcel()">Export</button>
        </div>
        
        <div id="retail-sales" class="tab-content active">
            <div id="retail-sales-chart" class="chart-container"></div>
        </div>
        
        <div id="shop-prices" class="tab-content">
            <div id="spm-chart" class="chart-container"></div>
        </div>
        
        <div id="consumer-sentiment" class="tab-content">
            <div id="csm-chart" class="chart-container"></div>
        </div>
        
        <div id="footfall" class="tab-content">
            <div id="ffm-chart" class="chart-container"></div>
        </div>
        
        <div id="custom-chart" class="tab-content">
            <div class="custom-chart-builder">
                <div class="series-selector">
                    <h3>Select Series (Max 8)</h3>
                    
                    <div class="series-group">
                        <div class="series-group-title">Retail Sales Monitor</div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="rsm-total" value="rsm-total" onchange="updateCustomChart()">
                            <label for="rsm-total">Total Sales</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="rsm-food" value="rsm-food" onchange="updateCustomChart()">
                            <label for="rsm-food">Food Sales</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="rsm-nonfood" value="rsm-nonfood" onchange="updateCustomChart()">
                            <label for="rsm-nonfood">Non-Food Sales</label>
                        </div>
                    </div>
                    
                    <div class="series-group">
                        <div class="series-group-title">Shop Price Monitor</div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="spm-all" value="spm-all" onchange="updateCustomChart()">
                            <label for="spm-all">All Items</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="spm-food" value="spm-food" onchange="updateCustomChart()">
                            <label for="spm-food">Food Prices</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="spm-nonfood" value="spm-nonfood" onchange="updateCustomChart()">
                            <label for="spm-nonfood">Non-Food Prices</label>
                        </div>
                    </div>
                    
                    <div class="series-group">
                        <div class="series-group-title">Consumer Sentiment Monitor</div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="csm-ukeconomy" value="csm-ukeconomy" onchange="updateCustomChart()">
                            <label for="csm-ukeconomy">UK Economy (Next 3m)</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="csm-currentfinance" value="csm-currentfinance" onchange="updateCustomChart()">
                            <label for="csm-currentfinance">Current Financial Situation</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="csm-personalfinance" value="csm-personalfinance" onchange="updateCustomChart()">
                            <label for="csm-personalfinance">Expected Financial Situation (Next 3m)</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="csm-borrowing" value="csm-borrowing" onchange="updateCustomChart()">
                            <label for="csm-borrowing">Borrowing (Next 3m)</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="csm-spending" value="csm-spending" onchange="updateCustomChart()">
                            <label for="csm-spending">Spending (Next 3m)</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="csm-retailspending" value="csm-retailspending" onchange="updateCustomChart()">
                            <label for="csm-retailspending">Retail Spending (Next 3m)</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="csm-saving" value="csm-saving" onchange="updateCustomChart()">
                            <label for="csm-saving">Saving (Next 3m)</label>
                        </div>
                    </div>
                    
                    <div class="series-group">
                        <div class="series-group-title">Footfall Monitor</div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="ffm-total" value="ffm-total" onchange="updateCustomChart()">
                            <label for="ffm-total">Total Retail</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="ffm-highstreets" value="ffm-highstreets" onchange="updateCustomChart()">
                            <label for="ffm-highstreets">High Streets</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="ffm-retailparks" value="ffm-retailparks" onchange="updateCustomChart()">
                            <label for="ffm-retailparks">Retail Parks</label>
                        </div>
                        <div class="series-checkbox">
                            <input type="checkbox" id="ffm-shopping" value="ffm-shopping" onchange="updateCustomChart()">
                            <label for="ffm-shopping">Shopping Centres</label>
                        </div>
                    </div>
                    
                    <div class="selection-counter" id="selection-counter">
                        0 / 8 series selected
                    </div>
                </div>
                
                <div class="custom-chart-display">
                    <div id="custom-chart-area" class="chart-container" style="display: none;"></div>
                    <div id="custom-chart-placeholder" class="custom-chart-placeholder">
                        Select series from the left to build your custom chart
                    </div>
                </div>
            </div>
        </div>
    </div>
    
    <!-- Questions Modal -->
    <div id="questions-modal" class="questions-modal" onclick="closeQuestionsModal(event)">
        <div class="questions-modal-content" onclick="event.stopPropagation()">
            <span class="questions-modal-close" onclick="closeQuestionsModal()">&times;</span>
            <h2>Consumer Sentiment Questions</h2>
            
            <div class="question-item">
                <div class="question-title">Expectations of the UK economy (next 3 months)</div>
                <div class="question-text">Over the next 3 months, do you expect the state of the UK economy to get better or worse? <strong>Base size: 2,000</strong></div>
            </div>
            
            <div class="question-item">
                <div class="question-title">Current financial situation</div>
                <div class="question-text">What is the best way to describe your current financial situation? <strong>Base size: 2,000</strong></div>
            </div>
            
            <div class="question-item">
                <div class="question-title">Expectations of personal finances (next 3 months)</div>
                <div class="question-text">Over the next 3 months, do you expect your personal finances to get better or worse? <strong>Base size: 2,000</strong></div>
            </div>
            
            <div class="question-item">
                <div class="question-title">Expectations for borrowing (next 3 months)</div>
                <div class="question-text">What are your expectations for borrowing over the next 3 months? Please only think about loans, overdrafts, credit etc. and not about mortgages. By 'usual' we'd like you to think about your typical borrowing habits. <strong>Base size: 2,000</strong></div>
            </div>
            
            <div class="question-item">
                <div class="question-title">Plans for spending (next 3 months)</div>
                <div class="question-text">What do you plan to do in relation to your spending over the next 3 months? By 'usual' we'd like you to think about your typical spending habits. <strong>Base size: 2,000</strong></div>
            </div>
            
            <div class="question-item">
                <div class="question-title">Plans for retail spending (next 3 months)</div>
                <div class="question-text">Reflecting on your retail spend across different categories, overall do you expect to spend more or less on retail items over the next 3 months? <strong>Base size: 2,000</strong></div>
            </div>
            
            <div class="question-item">
                <div class="question-title">Expectations for saving (next 3 months)</div>
                <div class="question-text">What are your expectations for saving over the next 3 months? By 'usual' we'd like you to think about your typical saving habits. <strong>Base size: 2,000</strong></div>
            </div>
        </div>
    </div>
    
    <!-- Export Modal -->
    <div id="export-modal" class="questions-modal">
        <div class="questions-modal-content" style="max-width: 500px;">
            <span class="questions-modal-close" onclick="closeExportModal()">&times;</span>
            <h2>Export to Excel</h2>
            
            <div style="margin: 20px 0;">
                <div style="margin-bottom: 15px;">
                    <label style="display: flex; align-items: center; cursor: pointer; padding: 15px; border: 2px solid #e0e0e0; border-radius: 8px; transition: all 0.3s ease;">
                        <input type="radio" name="export-type" value="current" checked onchange="toggleCustomExportOptions()" style="margin-right: 12px; width: 18px; height: 18px; cursor: pointer;">
                        <div>
                            <div style="font-weight: 600; color: #262262; margin-bottom: 4px;">Export Current Visual</div>
                            <div style="font-size: 13px; color: #666;">Export data currently displayed on screen</div>
                        </div>
                    </label>
                </div>
                
                <div style="margin-bottom: 15px;">
                    <label style="display: flex; align-items: center; cursor: pointer; padding: 15px; border: 2px solid #e0e0e0; border-radius: 8px; transition: all 0.3s ease;">
                        <input type="radio" name="export-type" value="custom" onchange="toggleCustomExportOptions()" style="margin-right: 12px; width: 18px; height: 18px; cursor: pointer;">
                        <div>
                            <div style="font-weight: 600; color: #262262; margin-bottom: 4px;">Custom Export</div>
                            <div style="font-size: 13px; color: #666;">Select specific series to export</div>
                        </div>
                    </label>
                </div>
                
                <div id="custom-export-options" style="display: none; margin-top: 20px; padding: 15px; background: #f8f8f8; border-radius: 8px; max-height: 400px; overflow-y: auto;">
                    <div style="margin-bottom: 15px; padding-bottom: 15px; border-bottom: 1px solid #e0e0e0;">
                        <div style="margin-bottom: 12px;">
                            <label style="display: block; font-weight: 600; color: #262262; font-size: 13px; margin-bottom: 6px;">Frequency:</label>
                            <select id="export-frequency-select" onchange="updateExportDateInputs()" style="width: 100%; padding: 6px 10px; border: 2px solid #e0e0e0; border-radius: 4px; font-family: 'Lato', sans-serif; font-size: 13px; background: white;">
                                <option value="monthly">Monthly</option>
                                <option value="quarterly">Quarterly</option>
                                <option value="annual">Annual</option>
                            </select>
                        </div>
                        <div>
                            <label style="display: block; font-weight: 600; color: #262262; font-size: 13px; margin-bottom: 6px;">Date Range:</label>
                            
                            <!-- Monthly/Quarterly inputs -->
                            <div id="export-month-inputs" style="display: flex; gap: 8px; align-items: center;">
                                <select id="export-start-month" style="flex: 1; padding: 6px 10px; border: 2px solid #e0e0e0; border-radius: 4px; font-family: 'Lato', sans-serif; font-size: 13px; background: white;">
                                    <option value="01">Jan</option>
                                    <option value="02">Feb</option>
                                    <option value="03">Mar</option>
                                    <option value="04">Apr</option>
                                    <option value="05">May</option>
                                    <option value="06">Jun</option>
                                    <option value="07">Jul</option>
                                    <option value="08">Aug</option>
                                    <option value="09">Sep</option>
                                    <option value="10">Oct</option>
                                    <option value="11">Nov</option>
                                    <option value="12">Dec</option>
                                </select>
                                <input type="number" id="export-start-year" placeholder="YYYY" min="2000" max="2030" style="flex: 1; padding: 6px 10px; border: 2px solid #e0e0e0; border-radius: 4px; font-family: 'Lato', sans-serif; font-size: 13px;">
                                <span style="color: #666; font-size: 13px;">to</span>
                                <select id="export-end-month" style="flex: 1; padding: 6px 10px; border: 2px solid #e0e0e0; border-radius: 4px; font-family: 'Lato', sans-serif; font-size: 13px; background: white;">
                                    <option value="01">Jan</option>
                                    <option value="02">Feb</option>
                                    <option value="03">Mar</option>
                                    <option value="04">Apr</option>
                                    <option value="05">May</option>
                                    <option value="06">Jun</option>
                                    <option value="07">Jul</option>
                                    <option value="08">Aug</option>
                                    <option value="09">Sep</option>
                                    <option value="10">Oct</option>
                                    <option value="11">Nov</option>
                                    <option value="12">Dec</option>
                                </select>
                                <input type="number" id="export-end-year" placeholder="YYYY" min="2000" max="2030" style="flex: 1; padding: 6px 10px; border: 2px solid #e0e0e0; border-radius: 4px; font-family: 'Lato', sans-serif; font-size: 13px;">
                            </div>
                            
                            <!-- Quarterly inputs -->
                            <div id="export-quarter-inputs" style="display: none; gap: 8px; align-items: center;">
                                <select id="export-start-quarter" style="flex: 1; padding: 6px 10px; border: 2px solid #e0e0e0; border-radius: 4px; font-family: 'Lato', sans-serif; font-size: 13px; background: white;">
                                    <option value="03">Q1</option>
                                    <option value="06">Q2</option>
                                    <option value="09">Q3</option>
                                    <option value="12">Q4</option>
                                </select>
                                <input type="number" id="export-start-year-q" placeholder="YYYY" min="2000" max="2030" style="flex: 1; padding: 6px 10px; border: 2px solid #e0e0e0; border-radius: 4px; font-family: 'Lato', sans-serif; font-size: 13px;">
                                <span style="color: #666; font-size: 13px;">to</span>
                                <select id="export-end-quarter" style="flex: 1; padding: 6px 10px; border: 2px solid #e0e0e0; border-radius: 4px; font-family: 'Lato', sans-serif; font-size: 13px; background: white;">
                                    <option value="03">Q1</option>
                                    <option value="06">Q2</option>
                                    <option value="09">Q3</option>
                                    <option value="12">Q4</option>
                                </select>
                                <input type="number" id="export-end-year-q" placeholder="YYYY" min="2000" max="2030" style="flex: 1; padding: 6px 10px; border: 2px solid #e0e0e0; border-radius: 4px; font-family: 'Lato', sans-serif; font-size: 13px;">
                            </div>
                            
                            <!-- Annual inputs -->
                            <div id="export-annual-inputs" style="display: none; gap: 8px; align-items: center;">
                                <input type="number" id="export-start-year-a" placeholder="YYYY" min="2000" max="2030" style="flex: 1; padding: 6px 10px; border: 2px solid #e0e0e0; border-radius: 4px; font-family: 'Lato', sans-serif; font-size: 13px;">
                                <span style="color: #666; font-size: 13px;">to</span>
                                <input type="number" id="export-end-year-a" placeholder="YYYY" min="2000" max="2030" style="flex: 1; padding: 6px 10px; border: 2px solid #e0e0e0; border-radius: 4px; font-family: 'Lato', sans-serif; font-size: 13px;">
                            </div>
                        </div>
                    </div>
                    
                    <div style="margin-bottom: 10px; font-weight: 600; color: #262262;">Select Series:</div>
                    
                    <div style="margin-bottom: 12px;">
                        <div style="font-weight: 600; color: #262262; font-size: 13px; margin-bottom: 6px;">Retail Sales Monitor</div>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="rsm-total" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Total Sales</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="rsm-food" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Food Sales</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="rsm-nonfood" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Non-Food Sales</span>
                        </label>
                    </div>
                    
                    <div style="margin-bottom: 12px;">
                        <div style="font-weight: 600; color: #262262; font-size: 13px; margin-bottom: 6px;">Shop Price Monitor</div>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="spm-all" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">All Items</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="spm-food" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Food Prices</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="spm-nonfood" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Non-Food Prices</span>
                        </label>
                    </div>
                    
                    <div style="margin-bottom: 12px;">
                        <div style="font-weight: 600; color: #262262; font-size: 13px; margin-bottom: 6px;">Consumer Sentiment Monitor</div>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="csm-ukeconomy" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">UK Economy (Next 3m)</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="csm-currentfinance" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Current Financial Situation</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="csm-personalfinance" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Expected Financial Situation (Next 3m)</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="csm-borrowing" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Borrowing (Next 3m)</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="csm-spending" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Spending (Next 3m)</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="csm-retailspending" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Retail Spending (Next 3m)</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="csm-saving" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Saving (Next 3m)</span>
                        </label>
                    </div>
                    
                    <div style="margin-bottom: 12px;">
                        <div style="font-weight: 600; color: #262262; font-size: 13px; margin-bottom: 6px;">Footfall Monitor</div>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="ffm-total" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Total Retail</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="ffm-highstreets" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">High Streets</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="ffm-retailparks" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Retail Parks</span>
                        </label>
                        <label style="display: flex; align-items: center; margin: 4px 0; cursor: pointer;">
                            <input type="checkbox" value="ffm-shopping" class="export-series-checkbox" style="margin-right: 8px;">
                            <span style="font-size: 14px;">Shopping Centres</span>
                        </label>
                    </div>
                </div>
            </div>
            
            <div style="display: flex; gap: 10px; justify-content: flex-end; margin-top: 20px;">
                <button onclick="closeExportModal()" style="padding: 10px 20px; background: #e0e0e0; color: #262262; border: none; border-radius: 4px; cursor: pointer; font-family: 'Lato', sans-serif; font-size: 14px; font-weight: 500;">
                    Cancel
                </button>
                <button onclick="executeExport()" style="padding: 10px 20px; background: #8CC747; color: white; border: none; border-radius: 4px; cursor: pointer; font-family: 'Lato', sans-serif; font-size: 14px; font-weight: 500;">
                    Export
                </button>
            </div>
        </div>
    </div>
    
    <script>
        // Store all chart data
        var chartData = {
            rsm: """ + json.dumps(rsm_dicts) + """,
            spm: """ + json.dumps(spm_dicts) + """,
            csm: """ + json.dumps(csm_dicts) + """,
            ffm: """ + json.dumps(ffm_dicts) + """
        };
        
        // Helper function to parse different date formats for proper sorting
        function parseDateForSorting(dateStr) {
            // Handle annual format: "2025"
            if (dateStr.match(/^\\d{4}$/)) {
                return parseInt(dateStr) * 100; // e.g., 202500 for 2025
            }
            // Handle monthly/quarterly format: "2025-01", "2025-03", etc.
            if (dateStr.match(/^\\d{4}-\\d{2}$/)) {
                return parseInt(dateStr.replace('-', '')); // e.g., 202501 for 2025-01
            }
            // Fallback to string comparison
            return dateStr;
        }
        
        // Format date as "Jan 2025" for hover display
        function formatDateForHover(dateStr) {
            // Handle annual format: "2025"
            if (dateStr.match(/^\\d{4}$/)) {
                return dateStr;
            }
            // Handle monthly/quarterly format: "2025-01", "2025-03", etc.
            if (dateStr.match(/^\\d{4}-\\d{2}$/)) {
                var parts = dateStr.split('-');
                var year = parts[0];
                var month = parts[1];
                var monthNames = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 
                                 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
                return monthNames[parseInt(month) - 1] + ' ' + year;
            }
            return dateStr;
        }
        
        // BRC color palette for custom chart (8 colors)
        var customColors = [
            '#92278F',  // Purple
            '#00BBCE',  // Light Blue
            '#262262',  // Dark Blue
            '#630460',  // Dark Purple
            '#FFD400',  // Yellow
            '#F06793',  // Pink
            '#8CC747',  // Green
            '#F37021'   // Orange
        ];
        
        // Series mapping for custom chart
        var seriesMapping = {
            'rsm-total': { dataset: 'rsm', column: 'Total', label: 'Total Sales' },
            'rsm-food': { dataset: 'rsm', column: 'Food', label: 'Food Sales' },
            'rsm-nonfood': { dataset: 'rsm', column: 'Non-Food', label: 'Non-Food Sales' },
            'spm-all': { dataset: 'spm', column: 'All Items', label: 'All Items Prices' },
            'spm-food': { dataset: 'spm', column: 'Food', label: 'Food Prices' },
            'spm-nonfood': { dataset: 'spm', column: 'Non-Food', label: 'Non-Food Prices' },
            'csm-ukeconomy': { dataset: 'csm', column: 'Expectations of the UK economy (next 3 months)', label: 'UK Economy (Next 3m)' },
            'csm-currentfinance': { dataset: 'csm', column: 'Current financial situation', label: 'Current Financial Situation' },
            'csm-personalfinance': { dataset: 'csm', column: 'Expectations of personal finances (next 3 months)', label: 'Expected Financial Situation (Next 3m)' },
            'csm-borrowing': { dataset: 'csm', column: 'Expectations for borrowing (next 3 months)', label: 'Borrowing (Next 3m)' },
            'csm-spending': { dataset: 'csm', column: 'Plans for spending (next 3 months)', label: 'Spending (Next 3m)' },
            'csm-retailspending': { dataset: 'csm', column: 'Plans for retail spending (next 3 months)', label: 'Retail Spending (Next 3m)' },
            'csm-saving': { dataset: 'csm', column: 'Expectations for saving (next 3 months)', label: 'Saving (Next 3m)' },
            'ffm-total': { dataset: 'ffm', column: 'Total Retail', label: 'Total Retail Footfall' },
            'ffm-highstreets': { dataset: 'ffm', column: 'High Streets', label: 'High Streets Footfall' },
            'ffm-retailparks': { dataset: 'ffm', column: 'Retail Parks', label: 'Retail Parks Footfall' },
            'ffm-shopping': { dataset: 'ffm', column: 'Shopping Centres', label: 'Shopping Centres Footfall' }
        };
        
        var customChartDateRange = { start: 0, end: 100 };
        var allDates = [];
        var customChartData = [];
        var currentDateRange = { min: 0, max: 100 }; // Global date range for top slider
        var currentTabDates = []; // Dates available for current tab
        
        var currentFrequency = 'monthly';
        var currentChartType = 'line';
        var currentTab = 'retail-sales';
        var chartsCreated = {
            'retail-sales-chart': false,
            'spm-chart': false,
            'csm-chart': false,
            'ffm-chart': false,
            'custom-chart-area': false
        };
        
        // Modal functions
        function openQuestionsModal() {
            document.getElementById('questions-modal').classList.add('active');
        }
        
        function closeQuestionsModal(event) {
            // Close if clicking outside modal or on close button
            if (!event || event.target.id === 'questions-modal' || event.target.classList.contains('questions-modal-close')) {
                document.getElementById('questions-modal').classList.remove('active');
            }
        }
        
        // Close modal with ESC key
        document.addEventListener('keydown', function(event) {
            if (event.key === 'Escape') {
                closeQuestionsModal();
            }
        });
        
        // Show/hide View Questions button based on active tab
        function updateViewQuestionsButton() {
            var viewQuestionsBtn = document.getElementById('view-questions-btn');
            if (currentTab === 'consumer-sentiment') {
                viewQuestionsBtn.classList.add('visible');
            } else {
                viewQuestionsBtn.classList.remove('visible');
            }
        }
        
        function changeMonitor(monitorValue) {
            // Create a fake event object for openTab
            var fakeEvent = {
                currentTarget: document.getElementById('monitor-select')
            };
            openTab(fakeEvent, monitorValue);
        }
        
        function createChart(chartId, chartType, frequency, displayType) {
            var data, layout;
            
            if (chartType === 'rsm') {
                data = chartData.rsm[frequency].data;
                layout = chartData.rsm[frequency].layout;
            } else if (chartType === 'spm') {
                data = chartData.spm[frequency].data;
                layout = chartData.spm[frequency].layout;
            } else if (chartType === 'csm') {
                data = chartData.csm[frequency].data;
                layout = chartData.csm[frequency].layout;
            } else if (chartType === 'ffm') {
                data = chartData.ffm[frequency].data;
                layout = chartData.ffm[frequency].layout;
            }
            
            // Convert to bar chart if needed
            if (displayType === 'bar') {
                data = data.map(function(trace) {
                    var barTrace = Object.assign({}, trace, {
                        type: 'bar',
                        marker: {
                            color: trace.line ? trace.line.color : trace.marker.color
                        }
                    });
                    // Remove text field to prevent labels on bars
                    delete barTrace.text;
                    // Update hovertemplate to use x instead of text
                    if (barTrace.hovertemplate && barTrace.hovertemplate.includes('%{text}')) {
                        barTrace.hovertemplate = barTrace.hovertemplate.replace('%{text}', '%{x}');
                    }
                    return barTrace;
                });
            }
            
            Plotly.newPlot(chartId, data, layout, {responsive: true, displayModeBar: true});
            chartsCreated[chartId] = true;
            
            // Initialize top date range slider for this chart
            if (data && data.length > 0 && data[0].x) {
                initializeTopDateRange(data[0].x);
            }
        }
        
        function updateChart(chartId, chartType, frequency, displayType) {
            var data, layout;
            
            if (chartType === 'rsm') {
                data = chartData.rsm[frequency].data;
                layout = chartData.rsm[frequency].layout;
            } else if (chartType === 'spm') {
                data = chartData.spm[frequency].data;
                layout = chartData.spm[frequency].layout;
            } else if (chartType === 'csm') {
                data = chartData.csm[frequency].data;
                layout = chartData.csm[frequency].layout;
            } else if (chartType === 'ffm') {
                data = chartData.ffm[frequency].data;
                layout = chartData.ffm[frequency].layout;
            }
            
            // Convert to bar chart if needed
            if (displayType === 'bar') {
                data = data.map(function(trace) {
                    var barTrace = Object.assign({}, trace, {
                        type: 'bar',
                        marker: {
                            color: trace.line ? trace.line.color : trace.marker.color
                        }
                    });
                    // Remove text field to prevent labels on bars
                    delete barTrace.text;
                    // Update hovertemplate to use x instead of text
                    if (barTrace.hovertemplate && barTrace.hovertemplate.includes('%{text}')) {
                        barTrace.hovertemplate = barTrace.hovertemplate.replace('%{text}', '%{x}');
                    }
                    return barTrace;
                });
            }
            
            // Use Plotly.react to update the chart efficiently
            var chartDiv = document.getElementById(chartId);
            if (chartDiv) {
                Plotly.react(chartId, data, layout, {responsive: true, displayModeBar: true});
            }
        }
        
        function changeChartType(chartType) {
            currentChartType = chartType;
            
            // Update button states
            var buttons = document.getElementsByClassName('chart-type-button');
            for (var i = 0; i < buttons.length; i++) {
                buttons[i].classList.remove('active');
            }
            event.currentTarget.classList.add('active');
            
            // Update all created charts
            if (chartsCreated['retail-sales-chart']) {
                updateChart('retail-sales-chart', 'rsm', currentFrequency, chartType);
            }
            if (chartsCreated['spm-chart']) {
                updateChart('spm-chart', 'spm', currentFrequency, chartType);
            }
            if (chartsCreated['csm-chart']) {
                updateChart('csm-chart', 'csm', currentFrequency, chartType);
            }
            if (chartsCreated['ffm-chart']) {
                updateChart('ffm-chart', 'ffm', currentFrequency, chartType);
            }
            
            // Update custom chart if it has selections
            if (currentTab === 'custom-chart' && customChartData.length > 0) {
                var checkboxes = document.querySelectorAll('.series-checkbox input[type="checkbox"]:checked');
                var selectedSeries = [];
                checkboxes.forEach(function(cb) {
                    selectedSeries.push(cb.value);
                });
                if (selectedSeries.length > 0) {
                    renderCustomChart(selectedSeries);
                }
            }
        }
        
        function changeFrequency(frequency) {
            currentFrequency = frequency;
            
            // Auto-switch chart type based on frequency
            if (frequency === 'annual' && currentChartType === 'line') {
                currentChartType = 'bar';
                updateChartTypeButtons('bar');
            } else if (frequency !== 'annual' && currentChartType === 'bar') {
                // Optional: switch back to line for monthly/quarterly
                // Remove these lines if you want to keep user's manual selection
                currentChartType = 'line';
                updateChartTypeButtons('line');
            }
            
            // Update all charts - create them if they don't exist yet
            if (chartsCreated['retail-sales-chart']) {
                updateChart('retail-sales-chart', 'rsm', frequency, currentChartType);
            }
            if (chartsCreated['spm-chart']) {
                updateChart('spm-chart', 'spm', frequency, currentChartType);
            }
            if (chartsCreated['csm-chart']) {
                updateChart('csm-chart', 'csm', frequency, currentChartType);
            }
            if (chartsCreated['ffm-chart']) {
                updateChart('ffm-chart', 'ffm', frequency, currentChartType);
            }
            
            // Update custom chart if it has selections
            if (currentTab === 'custom-chart' && customChartData.length > 0) {
                var checkboxes = document.querySelectorAll('.series-checkbox input[type="checkbox"]:checked');
                var selectedSeries = [];
                checkboxes.forEach(function(cb) {
                    selectedSeries.push(cb.value);
                });
                if (selectedSeries.length > 0) {
                    renderCustomChart(selectedSeries);
                }
            }
            
            // Update checkbox states based on new frequency (for annual CSM restriction)
            if (currentTab === 'custom-chart') {
                updateCustomChart();
            }
            
            if (currentTab !== 'custom-chart') {
                // For standard tabs, reinitialize date range with new frequency dates
                var chartType;
                if (currentTab === 'retail-sales') {
                    chartType = 'rsm';
                } else if (currentTab === 'shop-prices') {
                    chartType = 'spm';
                } else if (currentTab === 'consumer-sentiment') {
                    chartType = 'csm';
                } else if (currentTab === 'footfall') {
                    chartType = 'ffm';
                }
                
                if (chartType) {
                    var dataset = chartData[chartType][frequency];
                    if (dataset && dataset.data && dataset.data.length > 0 && dataset.data[0].x) {
                        initializeTopDateRange(dataset.data[0].x);
                    }
                }
            }
            
            // Also update the dropdown value to ensure it's in sync
            document.getElementById('frequency-select').value = frequency;
        }
        
        function updateChartTypeButtons(chartType) {
            var buttons = document.getElementsByClassName('chart-type-button');
            for (var i = 0; i < buttons.length; i++) {
                buttons[i].classList.remove('active');
                if ((chartType === 'line' && buttons[i].textContent === 'Line') ||
                    (chartType === 'bar' && buttons[i].textContent === 'Bar')) {
                    buttons[i].classList.add('active');
                }
            }
        }
        
        function openTab(evt, tabName) {
            var i, tabcontent;
            
            currentTab = tabName;
            
            // Update View Questions button visibility
            updateViewQuestionsButton();
            
            tabcontent = document.getElementsByClassName("tab-content");
            for (i = 0; i < tabcontent.length; i++) {
                tabcontent[i].classList.remove("active");
            }
            
            // Update the monitor dropdown to reflect current tab
            document.getElementById('monitor-select').value = tabName;
            
            document.getElementById(tabName).classList.add("active");
            
            // Handle custom chart tab differently
            if (tabName === 'custom-chart') {
                // Don't create chart - it's managed by checkboxes
                // If there's already custom chart data, initialize its date range
                if (allDates.length > 0) {
                    initializeTopDateRange(allDates);
                }
                return;
            }
            
            // Create or update chart based on tab
            var chartId, chartType;
            if (tabName === 'retail-sales') {
                chartId = 'retail-sales-chart';
                chartType = 'rsm';
            } else if (tabName === 'shop-prices') {
                chartId = 'spm-chart';
                chartType = 'spm';
            } else if (tabName === 'consumer-sentiment') {
                chartId = 'csm-chart';
                chartType = 'csm';
            } else if (tabName === 'footfall') {
                chartId = 'ffm-chart';
                chartType = 'ffm';
            }
            
            if (!chartsCreated[chartId]) {
                createChart(chartId, chartType, currentFrequency, currentChartType);
            } else {
                // Chart already exists, reinitialize the date range for this tab AND reset the visual
                var dataset = chartData[chartType][currentFrequency];
                if (dataset && dataset.data && dataset.data.length > 0 && dataset.data[0].x) {
                    initializeTopDateRange(dataset.data[0].x);
                    // Reset the chart to show full date range
                    var dates = dataset.data[0].x;
                    if (dates && dates.length > 0) {
                        updateStandardChartDateRange(dates[0], dates[dates.length - 1]);
                    }
                }
            }
            
            setTimeout(function() {
                Plotly.Plots.resize(chartId);
            }, 50);
        }
        
        // Custom chart functions
        function updateCustomChart() {
            var checkboxes = document.querySelectorAll('.series-checkbox input[type="checkbox"]');
            var selectedSeries = [];
            
            checkboxes.forEach(function(cb) {
                if (cb.checked) {
                    selectedSeries.push(cb.value);
                }
            });
            
            // In annual view only: prevent mixing CSM with other series
            if (currentFrequency === 'annual' && selectedSeries.length > 0) {
                var hasCSM = selectedSeries.some(function(s) { return s.startsWith('csm-'); });
                var hasOther = selectedSeries.some(function(s) { return !s.startsWith('csm-'); });
                
                checkboxes.forEach(function(cb) {
                    if (!cb.checked) {
                        // If CSM is selected, disable non-CSM checkboxes
                        if (hasCSM && !cb.value.startsWith('csm-')) {
                            cb.disabled = true;
                        }
                        // If non-CSM is selected, disable CSM checkboxes
                        else if (hasOther && cb.value.startsWith('csm-')) {
                            cb.disabled = true;
                        } else {
                            cb.disabled = false;
                        }
                    } else {
                        cb.disabled = false;
                    }
                });
            } else if (selectedSeries.length === 0 || currentFrequency !== 'annual') {
                // If nothing selected OR not in annual mode, enable everything
                checkboxes.forEach(function(cb) {
                    cb.disabled = false;
                });
            }
            
            // Update selection counter
            var counter = document.getElementById('selection-counter');
            counter.textContent = selectedSeries.length + ' / 8 series selected';
            
            if (selectedSeries.length >= 8) {
                counter.classList.add('max');
                // Disable unchecked boxes
                checkboxes.forEach(function(cb) {
                    if (!cb.checked) {
                        cb.disabled = true;
                    }
                });
            } else {
                counter.classList.remove('max');
            }
            
            // Show/hide chart
            if (selectedSeries.length === 0) {
                document.getElementById('custom-chart-area').style.display = 'none';
                document.getElementById('custom-chart-placeholder').style.display = 'flex';
            } else {
                document.getElementById('custom-chart-area').style.display = 'block';
                document.getElementById('custom-chart-placeholder').style.display = 'none';
                renderCustomChart(selectedSeries);
            }
        }
        
        function renderCustomChart(selectedSeries) {
            var traces = [];
            var allXValues = [];
            var allUniqueDates = new Set();
            var hasCSM = false;
            var hasOther = false;
            
            // First pass: check what types of data we have
            selectedSeries.forEach(function(seriesId) {
                var mapping = seriesMapping[seriesId];
                if (mapping.dataset === 'csm') {
                    hasCSM = true;
                } else {
                    hasOther = true;
                }
            });
            
            // Build traces for each selected series
            selectedSeries.forEach(function(seriesId, index) {
                var mapping = seriesMapping[seriesId];
                var dataset = chartData[mapping.dataset][currentFrequency];
                
                // Find the trace in the dataset
                var sourceTrace = dataset.data.find(function(t) {
                    return t.name === mapping.column;
                });
                
                if (sourceTrace) {
                    // Determine which y-axis to use based on data mix
                    var useYAxis;
                    if (hasCSM && hasOther) {
                        // Both types: CSM on left (y), others on right (y2)
                        useYAxis = mapping.dataset === 'csm' ? 'y' : 'y2';
                    } else {
                        // Only one type: always use primary y-axis (y)
                        useYAxis = 'y';
                    }
                    
                    var trace = {
                        x: sourceTrace.x,
                        y: sourceTrace.y,
                        name: mapping.label,
                        type: currentChartType === 'bar' ? 'bar' : 'scatter',
                        mode: 'lines',
                        line: { color: customColors[index % customColors.length], width: 2 },
                        connectgaps: false,  // Don't connect gaps in data
                        yaxis: useYAxis
                    };
                    
                    // Add text and hovertemplate only for non-bar charts
                    if (currentChartType !== 'bar') {
                        trace.text = sourceTrace.x.map(formatDateForHover);
                        trace.hovertemplate = mapping.dataset === 'csm' ? 'Date: %{text}<br>Value: %{y:.0f}' : 'Date: %{text}<br>Value: %{y:.1f}%';
                    } else {
                        // For bar charts, use simpler hover without text field
                        trace.hovertemplate = mapping.dataset === 'csm' ? 'Date: %{x}<br>Value: %{y:.0f}' : 'Date: %{x}<br>Value: %{y:.1f}%';
                    }
                    
                    if (currentChartType === 'bar') {
                        trace.marker = { color: customColors[index % customColors.length] };
                        delete trace.connectgaps;  // Not applicable for bar charts
                        delete trace.mode;
                        delete trace.line;
                    }
                    
                    traces.push(trace);
                    
                    // Collect all unique dates from all series
                    sourceTrace.x.forEach(function(date) {
                        allUniqueDates.add(date);
                    });
                }
            });
            
            // Convert set to sorted array - sort chronologically with proper date parsing
            allDates = Array.from(allUniqueDates).sort(function(a, b) {
                var aVal = parseDateForSorting(a);
                var bVal = parseDateForSorting(b);
                if (aVal < bVal) return -1;
                if (aVal > bVal) return 1;
                return 0;
            });
            
            // Store for date range filtering
            customChartData = traces;
            
            // Find the latest start date across all selected series (auto-reframe)
            var latestStartDate = null;
            traces.forEach(function(trace) {
                if (trace.x && trace.x.length > 0) {
                    var traceStartDate = trace.x[0];
                    if (!latestStartDate || parseDateForSorting(traceStartDate) > parseDateForSorting(latestStartDate)) {
                        latestStartDate = traceStartDate;
                    }
                }
            });
            
            // Initialize top date range slider with all unique dates
            initializeTopDateRange(allDates);
            
            // Auto-reframe to start from latest start date (removes confusion from missing early data)
            if (latestStartDate && allDates.length > 0) {
                var startIndex = allDates.indexOf(latestStartDate);
                if (startIndex > 0) {
                    // Set the slider to start from the latest start date
                    var minSlider = document.getElementById('top-range-min');
                    if (minSlider && allDates.length > 1) {
                        var percentageStart = (startIndex / (allDates.length - 1)) * 100;
                        minSlider.value = percentageStart;
                        currentDateRange.min = percentageStart;
                        updateTopSliderVisual();
                        
                        // Update the date labels to show the reframed range
                        document.getElementById('top-date-start-label').textContent = latestStartDate;
                        document.getElementById('top-date-end-label').textContent = allDates[allDates.length - 1];
                        
                        // Update the chart with the new date range
                        var startDate = allDates[startIndex];
                        var endDate = allDates[allDates.length - 1];
                        updateCustomChartDateRange(startDate, endDate);
                        return; // Exit early since we're calling updateCustomChartDateRange
                    }
                }
            }
            
            var layout = {
                font: { family: "Lato", size: 16 },
                xaxis: { 
                    showgrid: false, 
                    gridcolor: 'rgba(0,0,0,0.1)',
                    type: currentFrequency === 'annual' ? 'category' : '-'  // Use category for annual to prevent decimals
                },
                plot_bgcolor: 'rgba(255, 255, 255, 0)',
                legend: { orientation: 'h', y: 1.18, x: 0.0 },
                margin: { b: 60, t: 50 },
                barmode: currentChartType === 'bar' ? 'group' : undefined  // Group bars side by side
            };
            
            // Configure y-axes based on what data is present
            if (hasCSM && hasOther) {
                // Dual y-axes: CSM on left, others on right
                layout.yaxis = {
                    title: 'Net Balance',
                    showgrid: true,
                    gridcolor: 'rgba(0,0,0,0.1)',
                    side: 'left',
                    rangemode: currentChartType === 'bar' ? 'tozero' : 'normal'
                };
                layout.yaxis2 = {
                    title: 'Year Percentage Change (%)',
                    showgrid: false,
                    overlaying: 'y',
                    side: 'right',
                    rangemode: currentChartType === 'bar' ? 'tozero' : 'normal'
                };
            } else if (hasCSM) {
                // Only CSM: left axis
                layout.yaxis = {
                    title: 'Net Balance',
                    showgrid: true,
                    gridcolor: 'rgba(0,0,0,0.1)',
                    side: 'left',
                    rangemode: currentChartType === 'bar' ? 'tozero' : 'normal'
                };
            } else {
                // Only RSM/SPM/FFM: right axis
                layout.yaxis = {
                    title: 'Year Percentage Change (%)',
                    showgrid: true,
                    gridcolor: 'rgba(0,0,0,0.1)',
                    side: 'right',
                    rangemode: currentChartType === 'bar' ? 'tozero' : 'normal'
                };
            }
            
            Plotly.newPlot('custom-chart-area', traces, layout, { responsive: true, displayModeBar: true });
        }
        
        function updateTopSliderVisual() {
            var minSlider = document.getElementById('top-range-min');
            var maxSlider = document.getElementById('top-range-max');
            var sliderRange = document.getElementById('top-slider-range');
            
            if (!minSlider || !maxSlider || !sliderRange) return;
            
            var minVal = parseInt(minSlider.value);
            var maxVal = parseInt(maxSlider.value);
            
            // Prevent sliders from crossing
            if (minVal > maxVal - 1) {
                minSlider.value = maxVal - 1;
                minVal = maxVal - 1;
            }
            if (maxVal < minVal + 1) {
                maxSlider.value = minVal + 1;
                maxVal = minVal + 1;
            }
            
            // Update visual range indicator
            sliderRange.style.left = minVal + '%';
            sliderRange.style.width = (maxVal - minVal) + '%';
            
            currentDateRange = { min: minVal, max: maxVal };
        }
        
        function initializeTopDateRange(dates) {
            if (!dates || dates.length === 0) return;
            
            // Sort dates properly before setting
            var sortedDates = dates.slice().sort(function(a, b) {
                var aVal = parseDateForSorting(a);
                var bVal = parseDateForSorting(b);
                if (aVal < bVal) return -1;
                if (aVal > bVal) return 1;
                return 0;
            });
            
            currentTabDates = sortedDates;
            
            // Reset sliders to full range
            var minSlider = document.getElementById('top-range-min');
            var maxSlider = document.getElementById('top-range-max');
            if (minSlider && maxSlider) {
                minSlider.value = 0;
                maxSlider.value = 100;
                currentDateRange = { min: 0, max: 100 };
                updateTopSliderVisual();
            }
            
            // Update labels
            document.getElementById('top-date-start-label').textContent = sortedDates[0];
            document.getElementById('top-date-end-label').textContent = sortedDates[sortedDates.length - 1];
        }
        
        function updateTopDateRange() {
            updateTopSliderVisual();
            
            if (currentTabDates.length === 0) return;
            
            var minSlider = document.getElementById('top-range-min');
            var maxSlider = document.getElementById('top-range-max');
            
            if (!minSlider || !maxSlider) return;
            
            var startIndex = Math.floor((parseInt(minSlider.value) / 100) * (currentTabDates.length - 1));
            var endIndex = Math.ceil((parseInt(maxSlider.value) / 100) * (currentTabDates.length - 1));
            
            if (endIndex <= startIndex) {
                endIndex = startIndex + 1;
            }
            if (endIndex >= currentTabDates.length) {
                endIndex = currentTabDates.length - 1;
            }
            
            var startDate = currentTabDates[startIndex];
            var endDate = currentTabDates[endIndex];
            
            // Update labels
            document.getElementById('top-date-start-label').textContent = startDate;
            document.getElementById('top-date-end-label').textContent = endDate;
            
            // Update the current chart based on active tab
            if (currentTab === 'custom-chart') {
                updateCustomChartDateRange(startDate, endDate);
            } else {
                updateStandardChartDateRange(startDate, endDate);
            }
        }
        
        function updateStandardChartDateRange(startDate, endDate) {
            var chartId, chartType;
            
            if (currentTab === 'retail-sales') {
                chartId = 'retail-sales-chart';
                chartType = 'rsm';
            } else if (currentTab === 'shop-prices') {
                chartId = 'spm-chart';
                chartType = 'spm';
            } else if (currentTab === 'consumer-sentiment') {
                chartId = 'csm-chart';
                chartType = 'csm';
            } else if (currentTab === 'footfall') {
                chartId = 'ffm-chart';
                chartType = 'ffm';
            } else {
                return;
            }
            
            var dataset = chartData[chartType][currentFrequency];
            var filteredData = dataset.data.map(function(trace) {
                var startIdx = 0;
                var endIdx = trace.x.length - 1;
                
                for (var i = 0; i < trace.x.length; i++) {
                    if (trace.x[i] >= startDate) {
                        startIdx = i;
                        break;
                    }
                }
                
                for (var i = trace.x.length - 1; i >= 0; i--) {
                    if (trace.x[i] <= endDate) {
                        endIdx = i;
                        break;
                    }
                }
                
                var filteredTrace = {
                    x: trace.x.slice(startIdx, endIdx + 1),
                    y: trace.y.slice(startIdx, endIdx + 1),
                    text: trace.text ? trace.text.slice(startIdx, endIdx + 1) : undefined,  // Preserve text for hover
                    name: trace.name,
                    type: currentChartType === 'bar' ? 'bar' : 'scatter',
                    mode: 'lines',
                    hovertemplate: trace.hovertemplate,  // Preserve hover template
                    visible: trace.visible  // Preserve visibility (for CSM legendonly traces)
                };
                
                if (currentChartType === 'bar') {
                    filteredTrace.marker = { color: trace.line ? trace.line.color : trace.marker.color };
                    delete filteredTrace.mode;
                    delete filteredTrace.text;  // Remove text for bars to prevent labels
                    // Update hovertemplate to use x instead of text for bars
                    if (filteredTrace.hovertemplate && filteredTrace.hovertemplate.includes('%{text}')) {
                        filteredTrace.hovertemplate = filteredTrace.hovertemplate.replace('%{text}', '%{x}');
                    }
                } else {
                    filteredTrace.line = trace.line;
                }
                
                return filteredTrace;
            });
            
            Plotly.react(chartId, filteredData, dataset.layout, {responsive: true, displayModeBar: true});
        }
        
        function updateCustomChartDateRange(startDate, endDate) {
            if (customChartData.length === 0) return;
            
            var hasCSM = false;
            var hasOther = false;
            
            var filteredTraces = customChartData.map(function(trace) {
                var traceStartIndex = 0;
                var traceEndIndex = trace.x.length - 1;
                
                // Track which data types we have by checking trace names
                if (trace.name.includes('Economy') || trace.name.includes('Financial') || 
                    trace.name.includes('Borrowing') || trace.name.includes('Spending') || trace.name.includes('Saving')) {
                    hasCSM = true;
                } else {
                    hasOther = true;
                }
                
                for (var i = 0; i < trace.x.length; i++) {
                    if (trace.x[i] >= startDate) {
                        traceStartIndex = i;
                        break;
                    }
                }
                
                for (var i = trace.x.length - 1; i >= 0; i--) {
                    if (trace.x[i] <= endDate) {
                        traceEndIndex = i;
                        break;
                    }
                }
                
                if (traceEndIndex < traceStartIndex) {
                    traceEndIndex = traceStartIndex;
                }
                
                var filteredTrace = {
                    x: trace.x.slice(traceStartIndex, traceEndIndex + 1),
                    y: trace.y.slice(traceStartIndex, traceEndIndex + 1),
                    text: trace.text ? trace.text.slice(traceStartIndex, traceEndIndex + 1) : undefined,  // Preserve text for hover
                    name: trace.name,
                    type: trace.type || 'scatter',
                    mode: trace.mode || 'lines',
                    connectgaps: false,
                    yaxis: trace.yaxis,  // Preserve the yaxis assignment
                    hovertemplate: trace.hovertemplate  // Preserve hover template
                };
                
                if (trace.line) {
                    filteredTrace.line = JSON.parse(JSON.stringify(trace.line));
                }
                
                if (trace.marker) {
                    filteredTrace.marker = JSON.parse(JSON.stringify(trace.marker));
                    delete filteredTrace.connectgaps;
                }
                
                return filteredTrace;
            });
            
            var layout = {
                font: { family: "Lato", size: 16 },
                xaxis: { 
                    showgrid: false, 
                    gridcolor: 'rgba(0,0,0,0.1)',
                    type: currentFrequency === 'annual' ? 'category' : '-'  // Use category for annual to prevent decimals
                },
                plot_bgcolor: 'rgba(255, 255, 255, 0)',
                legend: { orientation: 'h', y: 1.18, x: 0.0 },
                margin: { b: 60, t: 50 },
                barmode: currentChartType === 'bar' ? 'group' : undefined  // Group bars side by side
            };
            
            // Configure y-axes based on what data is present
            if (hasCSM && hasOther) {
                // Dual y-axes: CSM on left, others on right
                layout.yaxis = {
                    title: 'Net Balance',
                    showgrid: true,
                    gridcolor: 'rgba(0,0,0,0.1)',
                    side: 'left',
                    rangemode: currentChartType === 'bar' ? 'tozero' : 'normal'
                };
                layout.yaxis2 = {
                    title: 'Year Percentage Change (%)',
                    showgrid: false,
                    overlaying: 'y',
                    side: 'right',
                    rangemode: currentChartType === 'bar' ? 'tozero' : 'normal'
                };
            } else if (hasCSM) {
                // Only CSM: left axis
                layout.yaxis = {
                    title: 'Net Balance',
                    showgrid: true,
                    gridcolor: 'rgba(0,0,0,0.1)',
                    side: 'left',
                    rangemode: currentChartType === 'bar' ? 'tozero' : 'normal'
                };
            } else {
                // Only RSM/SPM/FFM: right axis
                layout.yaxis = {
                    title: 'Year Percentage Change (%)',
                    showgrid: true,
                    gridcolor: 'rgba(0,0,0,0.1)',
                    side: 'right',
                    rangemode: currentChartType === 'bar' ? 'tozero' : 'normal'
                };
            }
            
            Plotly.react('custom-chart-area', filteredTraces, layout, { responsive: true, displayModeBar: true });
        }
        
        function updateSliderVisual() {
            // Legacy function - now redirects to top slider
            updateTopSliderVisual();
        }
        
        function updateDateRange() {
            // Legacy function - now redirects to top slider
            updateTopDateRange();
        }
        
        // Export modal functions
        function exportToExcel() {
            // Populate frequency dropdown with current frequency
            document.getElementById('export-frequency-select').value = currentFrequency;
            
            // Update date inputs based on frequency
            updateExportDateInputs();
            
            // Open the export modal
            document.getElementById('export-modal').style.display = 'block';
        }
        
        function updateExportDateInputs() {
            var freq = document.getElementById('export-frequency-select').value;
            
            // Hide all input sets
            document.getElementById('export-month-inputs').style.display = 'none';
            document.getElementById('export-quarter-inputs').style.display = 'none';
            document.getElementById('export-annual-inputs').style.display = 'none';
            
            if (currentTabDates.length === 0) return;
            
            var startIndex = Math.floor((currentDateRange.min / 100) * (currentTabDates.length - 1));
            var endIndex = Math.ceil((currentDateRange.max / 100) * (currentTabDates.length - 1));
            
            if (endIndex >= currentTabDates.length) {
                endIndex = currentTabDates.length - 1;
            }
            
            var startDate = currentTabDates[startIndex] || currentTabDates[0];
            var endDate = currentTabDates[endIndex] || currentTabDates[currentTabDates.length - 1];
            
            if (freq === 'monthly') {
                document.getElementById('export-month-inputs').style.display = 'flex';
                // Parse YYYY-MM format
                var startParts = startDate.split('-');
                var endParts = endDate.split('-');
                document.getElementById('export-start-month').value = startParts[1] || '01';
                document.getElementById('export-start-year').value = startParts[0] || '';
                document.getElementById('export-end-month').value = endParts[1] || '12';
                document.getElementById('export-end-year').value = endParts[0] || '';
            } else if (freq === 'quarterly') {
                document.getElementById('export-quarter-inputs').style.display = 'flex';
                // Parse YYYY-MM format and convert to quarter
                var startParts = startDate.split('-');
                var endParts = endDate.split('-');
                document.getElementById('export-start-quarter').value = startParts[1] || '03';
                document.getElementById('export-start-year-q').value = startParts[0] || '';
                document.getElementById('export-end-quarter').value = endParts[1] || '12';
                document.getElementById('export-end-year-q').value = endParts[0] || '';
            } else if (freq === 'annual') {
                document.getElementById('export-annual-inputs').style.display = 'flex';
                // Parse YYYY format
                document.getElementById('export-start-year-a').value = startDate;
                document.getElementById('export-end-year-a').value = endDate;
            }
        }
        
        function closeExportModal() {
            document.getElementById('export-modal').style.display = 'none';
        }
        
        function toggleCustomExportOptions() {
            var customRadio = document.querySelector('input[name="export-type"][value="custom"]');
            var customOptions = document.getElementById('custom-export-options');
            
            if (customRadio.checked) {
                customOptions.style.display = 'block';
            } else {
                customOptions.style.display = 'none';
            }
        }
        
        function executeExport() {
            var exportType = document.querySelector('input[name="export-type"]:checked').value;
            
            if (exportType === 'current') {
                // Export current visual
                exportCurrentVisual();
            } else {
                // Export custom selection
                exportCustomSelection();
            }
            
            // Close modal
            closeExportModal();
        }
        
        function exportCurrentVisual() {
            var data, filename;
            
            if (currentTab === 'retail-sales') {
                data = chartData.rsm[currentFrequency].data;
                filename = 'Retail_Sales_' + currentFrequency + '.xlsx';
            } else if (currentTab === 'shop-prices') {
                data = chartData.spm[currentFrequency].data;
                filename = 'Shop_Prices_' + currentFrequency + '.xlsx';
            } else if (currentTab === 'consumer-sentiment') {
                data = chartData.csm[currentFrequency].data;
                filename = 'Consumer_Sentiment_' + currentFrequency + '.xlsx';
            } else if (currentTab === 'footfall') {
                data = chartData.ffm[currentFrequency].data;
                filename = 'Footfall_' + currentFrequency + '.xlsx';
            } else if (currentTab === 'custom-chart') {
                // Export custom chart data
                if (customChartData.length === 0) {
                    alert('Please select series to export');
                    return;
                }
                data = customChartData;
                filename = 'Custom_Chart_' + currentFrequency + '.xlsx';
                
                // For custom chart, we need to handle different date ranges per series
                var allDatesSet = new Set();
                data.forEach(function(trace) {
                    trace.x.forEach(function(date) {
                        allDatesSet.add(date);
                    });
                });
                
                var allDatesSorted = Array.from(allDatesSet).sort(function(a, b) {
                    if (a < b) return -1;
                    if (a > b) return 1;
                    return 0;
                });
                
                // Build worksheet with proper alignment
                var wsData = [];
                var headers = ['Date'];
                data.forEach(function(trace) {
                    headers.push(trace.name);
                });
                wsData.push(headers);
                
                // For each date, find the corresponding value in each series
                allDatesSorted.forEach(function(date) {
                    var row = [date];
                    data.forEach(function(trace) {
                        var index = trace.x.indexOf(date);
                        if (index !== -1) {
                            row.push(trace.y[index]);
                        } else {
                            row.push(''); // Empty cell if this series doesn't have data for this date
                        }
                    });
                    wsData.push(row);
                });
                
                // Create workbook
                var wb = XLSX.utils.book_new();
                var ws = XLSX.utils.aoa_to_sheet(wsData);
                XLSX.utils.book_append_sheet(wb, ws, "Data");
                XLSX.writeFile(wb, filename);
                return;
            } else {
                return;
            }
            
            // Build worksheet data for non-custom charts
            var wsData = [];
            var headers = ['Date'];
            
            data.forEach(function(trace) {
                headers.push(trace.name);
            });
            wsData.push(headers);
            
            // Assuming all traces have same x-axis (dates) for standard charts
            var dates = data[0].x;
            for (var i = 0; i < dates.length; i++) {
                var row = [dates[i]];
                data.forEach(function(trace) {
                    row.push(trace.y[i]);
                });
                wsData.push(row);
            }
            
            // Create workbook
            var wb = XLSX.utils.book_new();
            var ws = XLSX.utils.aoa_to_sheet(wsData);
            XLSX.utils.book_append_sheet(wb, ws, "Data");
            
            // Download
            XLSX.writeFile(wb, filename);
        }
        
        function exportCustomSelection() {
            var checkboxes = document.querySelectorAll('.export-series-checkbox:checked');
            
            if (checkboxes.length === 0) {
                alert('Please select at least one series to export');
                return;
            }
            
            // Get selected frequency from the export modal
            var exportFrequency = document.getElementById('export-frequency-select').value;
            
            // Build start and end dates based on frequency
            var exportStartDate, exportEndDate;
            
            if (exportFrequency === 'monthly') {
                var startMonth = document.getElementById('export-start-month').value;
                var startYear = document.getElementById('export-start-year').value;
                var endMonth = document.getElementById('export-end-month').value;
                var endYear = document.getElementById('export-end-year').value;
                exportStartDate = startYear + '-' + startMonth;
                exportEndDate = endYear + '-' + endMonth;
            } else if (exportFrequency === 'quarterly') {
                var startQuarter = document.getElementById('export-start-quarter').value;
                var startYear = document.getElementById('export-start-year-q').value;
                var endQuarter = document.getElementById('export-end-quarter').value;
                var endYear = document.getElementById('export-end-year-q').value;
                exportStartDate = startYear + '-' + startQuarter;
                exportEndDate = endYear + '-' + endQuarter;
            } else if (exportFrequency === 'annual') {
                exportStartDate = document.getElementById('export-start-year-a').value;
                exportEndDate = document.getElementById('export-end-year-a').value;
            }
            
            var selectedSeries = [];
            checkboxes.forEach(function(cb) {
                selectedSeries.push(cb.value);
            });
            
            // Build data from selected series using the export frequency
            var traces = [];
            var allUniqueDates = new Set();
            
            selectedSeries.forEach(function(seriesId) {
                var mapping = seriesMapping[seriesId];
                var dataset = chartData[mapping.dataset][exportFrequency];
                
                // Find the trace in the dataset
                var sourceTrace = dataset.data.find(function(t) {
                    return t.name === mapping.column;
                });
                
                if (sourceTrace) {
                    // Filter by date range
                    var filteredX = [];
                    var filteredY = [];
                    
                    for (var i = 0; i < sourceTrace.x.length; i++) {
                        if (sourceTrace.x[i] >= exportStartDate && sourceTrace.x[i] <= exportEndDate) {
                            filteredX.push(sourceTrace.x[i]);
                            filteredY.push(sourceTrace.y[i]);
                            allUniqueDates.add(sourceTrace.x[i]);
                        }
                    }
                    
                    traces.push({
                        name: mapping.label,
                        x: filteredX,
                        y: filteredY
                    });
                }
            });
            
            // Convert set to sorted array
            var allDatesSorted = Array.from(allUniqueDates).sort(function(a, b) {
                var aVal = parseDateForSorting(a);
                var bVal = parseDateForSorting(b);
                if (aVal < bVal) return -1;
                if (aVal > bVal) return 1;
                return 0;
            });
            
            // Build worksheet with proper alignment
            var wsData = [];
            var headers = ['Date'];
            traces.forEach(function(trace) {
                headers.push(trace.name);
            });
            wsData.push(headers);
            
            // For each date, find the corresponding value in each series
            allDatesSorted.forEach(function(date) {
                var row = [date];
                traces.forEach(function(trace) {
                    var index = trace.x.indexOf(date);
                    if (index !== -1) {
                        row.push(trace.y[index]);
                    } else {
                        row.push(''); // Empty cell if this series doesn't have data for this date
                    }
                });
                wsData.push(row);
            });
            
            // Create workbook
            var wb = XLSX.utils.book_new();
            var ws = XLSX.utils.aoa_to_sheet(wsData);
            XLSX.utils.book_append_sheet(wb, ws, "Data");
            
            // Download
            var filename = 'Custom_Export_' + exportFrequency + '.xlsx';
            XLSX.writeFile(wb, filename);
        }
        
        window.addEventListener('load', function() {
            createChart('retail-sales-chart', 'rsm', 'monthly', 'line');
        });
    </script>
</body>
</html>"""
    
    return html_content

def upload_to_github(html_content, github_filename):
    if not GITHUB_TOKEN:
        print("GITHUB_TOKEN is not set - set it as a Windows environment variable to upload.")
        return None
    try:
        auth = Auth.Token(GITHUB_TOKEN)
        g = Github(auth=auth)
        repo = g.get_repo(GITHUB_REPO)
        
        try:
            file = repo.get_contents(github_filename)
            repo.update_file(
                github_filename,
                "Update " + github_filename + " - " + datetime.now().strftime('%Y-%m-%d %H:%M'),
                html_content,
                file.sha
            )
            print("Updated: " + github_filename)
        except:
            repo.create_file(
                github_filename,
                "Add " + github_filename + " - " + datetime.now().strftime('%Y-%m-%d %H:%M'),
                html_content
            )
            print("Created: " + github_filename)
        
        url = "https://" + GITHUB_USERNAME.lower() + ".github.io/interactive-visuals/" + github_filename
        return url
        
    except Exception as e:
        print("Error uploading " + github_filename + ": " + str(e))
        return None

print("\n" + "="*70)
print("BUILDING DATA TRACKER...")
print("="*70)

# Create HTML with all frequency versions
rsm_figures = {
    'monthly': rsm_monthly_fig,
    'quarterly': rsm_quarterly_fig,
    'annual': rsm_annual_fig
}

spm_figures = {
    'monthly': spm_monthly_fig,
    'quarterly': spm_quarterly_fig,
    'annual': spm_annual_fig
}

csm_figures = {
    'monthly': csm_monthly_fig,
    'quarterly': csm_quarterly_fig,
    'annual': csm_annual_fig
}

ffm_figures = {
    'monthly': ffm_monthly_fig,
    'quarterly': ffm_quarterly_fig,
    'annual': ffm_annual_fig
}

tabbed_html = create_tabbed_html(rsm_figures, spm_figures, csm_figures, ffm_figures)

# ── Save ──────────────────────────────────────────────────────────────────
OUT_HTML = path + "data-tracker.html"
print(f"\n1. Saving to {OUT_HTML} ...")
with open(OUT_HTML, "w", encoding="utf-8") as f:
    f.write(tabbed_html)
print(f"   Saved ({len(tabbed_html) / 1024:,.0f} KB)")

# ── GitHub ────────────────────────────────────────────────────────────────
print("\n2. Uploading to GitHub...")
url = upload_to_github(tabbed_html, "data-tracker.html")

print("\n" + "="*65)
if url:
    print(" Done! View at:")
    print(f" {url}")
    print("="*65)
else:
    print(" ERROR: Failed to upload. Check the error message above.")
    print("="*65)