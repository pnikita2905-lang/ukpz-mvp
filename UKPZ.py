import streamlit as st
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import pandas as pd
import numpy as np
import warnings
warnings.filterwarnings('ignore')

# --- Настройки страницы и стили ---
st.set_page_config(page_title="УКПЗ Симулятор", layout="wide", page_icon="🛢️")
st.title("УКПЗ: Симулятор управления горизонтальной скважиной")

# Стили для центрирования текста в таблицах
st.markdown("""
<style>
    [data-testid="stDataFrame"] table { text-align: center !important; }
    [data-testid="stDataFrame"] th { text-align: center !important; }
    [data-testid="stDataFrame"] td { text-align: center !important; }
    .stMarkdown { font-size: 14px; }
</style>
""", unsafe_allow_html=True)

NUM_ZONES = 5
mode = st.radio("Режим работы", ["Добыча (Приток)", "Закачка (ППД)"], horizontal=True)

# --- ВВОД ПАРАМЕТРОВ ---
st.sidebar.header("Параметры по интервалам")
params = []

if mode == "Добыча (Приток)":
    for i in range(NUM_ZONES):
        with st.sidebar.expander(f"Интервал {i+1}"):
            p = st.slider("Давление (МПа)", 0.0, 25.0, 10.0, 0.5, key=f"p_{i}")
            t = st.slider("Температура (°C)", 0.0, 60.0, 20.0, 1.0, key=f"t_{i}")
            v = st.slider("Вязкость (сПз)", 0.001, 111.0, 15.0, 0.1, key=f"v_{i}")
            params.append({"p": p, "t": t, "v": v, "inj": None})
else:
    for i in range(NUM_ZONES):
        with st.sidebar.expander(f"Интервал {i+1}"):
            # Приёмистость от 0 до 300
            inj = st.slider("Приёмистость (м3/сут)", 0, 300, 150, 10, key=f"inj_{i}")
            # Давление убрано из ввода в режиме закачки
            params.append({"p": None, "t": None, "v": None, "inj": inj})

# --- ЛОГИКА РАСЧЕТА ---
zone_data = []
schedule_df = pd.DataFrame()
metrics_values = {"avg": 0, "total": 0}

if mode == "Добыча (Приток)":
    for i, d in enumerate(params):
        status = "Открыт"
        reason = "Нормальный режим"
        # Логика притока
        if d["t"] < 10.0 or d["v"] < 0.01:
            status = "Закрыт"
            reason = "Прорыв газа (Т < 10°C или Вязк < 0.01 сПз)"
        elif d["v"] < 2.0:
            status = "Закрыт"
            reason = "Прорыв воды (Вязк < 2.0 сПз)"
        zone_data.append({
            "Интервал": f"Зона {i+1}", 
            "Давление": d["p"], "Температура": d["t"], "Вязкость": d["v"], 
            "Статус": status, "Причина": reason
        })
else:
    # --- ЛОГИКА ЗАКАЧКИ ---
    inj_values = [d["inj"] for d in params]
    avg_inj = sum(inj_values) / NUM_ZONES
    threshold = avg_inj * 1.3
    
    active_indices = []
    for i, q in enumerate(inj_values):
        if q > threshold:
            zone_data.append({
                "Интервал": f"Зона {i+1}", "Приёмистость": q, 
                "Статус": "Закрыт", "Причина": f"Прорыв закачки (>30% от средней {avg_inj:.0f} м3/сут)"
            })
        else:
            active_indices.append(i)
            zone_data.append({
                "Интервал": f"Зона {i+1}", "Приёмистость": q, 
                "Статус": "Открыт", "Причина": "Работает по графику оптимизации"
            })

    # --- ОПТИМИЗАЦИЯ РАСПИСАНИЯ ---
    table_rows = []
    final_daily_vol_per_zone = 0.0
    
    if active_indices:
        active_qs = [inj_values[i] for i in active_indices]
        n = len(active_qs)
        joint_factor = 0.8
        qs_joint = [q * joint_factor for q in active_qs]

        S1 = sum(1/q for q in active_qs)
        S2 = sum(qj/q for qj, q in zip(qs_joint, active_qs))

        best_y = 0.0
        best_V = 0.0
        best_x = [0.0] * n

        # Перебор совместного времени
        for y in np.linspace(0, 24, 1000):
            V_cand = (24.0 + y * (S2 - 1.0)) / S1
            x_cand = [(V_cand - qs_joint[i] * y) / active_qs[i] for i in range(n)]
            
            if all(x >= -1e-3 for x in x_cand):
                if V_cand > best_V:
                    best_V = V_cand
                    best_y = y
                    best_x = x_cand

        final_daily_vol_per_zone = best_V

        for i in range(NUM_ZONES):
            if i in active_indices:
                idx = active_indices.index(i)
                h_solo = best_x[idx]
                h_joint = best_y
                h_total = h_solo + h_joint
                table_rows.append({
                    "Интервал": f"Интервал {i+1}",
                    "Соло-режим (ч)": h_solo,
                    "Совместный режим (ч)": h_joint,
                    "Итого (ч)": h_total,
                    "Статус": "Открыт"
                })
            else:
                table_rows.append({
                    "Интервал": f"Интервал {i+1}",
                    "Соло-режим (ч)": 0.0,
                    "Совместный режим (ч)": 0.0,
                    "Итого (ч)": 0.0,
                    "Статус": "Закрыт"
                })
    else:
        for i in range(NUM_ZONES):
            table_rows.append({
                "Интервал": f"Интервал {i+1}",
                "Соло-режим (ч)": 0.0, "Совместный режим (ч)": 0.0,
                "Итого (ч)": 0.0, "Статус": "Закрыт"
            })
            
    schedule_df = pd.DataFrame(table_rows)
    metrics_values["avg"] = round(avg_inj, 1)
    # Общая закачка считаем, но не выводим в метриках по требованию

# --- ВИЗУАЛИЗАЦИЯ СХЕМЫ (Исправлены координаты для избежания наложения) ---
fig, ax = plt.subplots(figsize=(14, 5)) # Увеличена высота фигуры
ax.set_xlim(0, NUM_ZONES * 2.5 + 0.5) # Увеличен шаг по X
ax.set_ylim(0, 12) # Увеличен диапазон по Y для разнесения текста
ax.axis('off')

# Фон пласта (поднят выше)
ax.fill_between([0.4, NUM_ZONES*2.5+0.1], 9.0, 11.5, color='#F0F4F8', alpha=0.7)
ax.text(0.5, 11.2, "Пласт / Коллектор", fontsize=11, color='#555555', style='italic')

# Ствол скважины (центр по Y=6)
ax.plot([0.4, NUM_ZONES*2.5+0.1], [6, 6], color='#2C3E50', linewidth=6, zorder=1)
ax.plot([0.4, NUM_ZONES*2.5+0.1], [6, 6], color='#BDC3C7', linestyle='--', linewidth=1.5, zorder=2)

for i, data in enumerate(zone_data):
    x = i * 2.5 + 1.25 # Шаг 2.5 вместо 2.2
    y = 6
    
    color = "#27AE60" if data["Статус"] == "Открыт" else "#C0392B"
    
    # Клапан
    circle = patches.Circle((x, y), radius=0.4, facecolor=color, edgecolor='black', linewidth=1.5, alpha=0.9, zorder=3)
    ax.add_patch(circle)
    ax.text(x, y, "ОТК" if data["Статус"]=="Открыт" else "ЗАК", ha='center', va='center', color='white', fontsize=9, fontweight='bold', zorder=4)
    
    # Стрелки потока
    if data["Статус"] == "Открыт":
        ax.arrow(x, 10.5, 0, -3.8, head_width=0.15, head_length=0.25, fc=color, ec=color, alpha=0.6, zorder=2)
        ax.arrow(x, 1.5, 0, 3.8, head_width=0.15, head_length=0.25, fc=color, ec=color, alpha=0.6, zorder=2)
        
    # Текст Зоны (выше стрелок)
    ax.text(x, 10.0, f"Зона {i+1}", ha='center', fontsize=10, fontweight='bold')
    
    # Текст Причины (внизу, с запасом)
    ax.text(x, 0.8, data["Причина"], ha='center', fontsize=8, color='#7F8C8D', fontweight='bold', wrap=True)

plt.tight_layout()

# --- ИНТЕРФЕЙС ---
st.subheader("Сводная таблица состояния")
df_status = pd.DataFrame(zone_data)
st.dataframe(df_status, hide_index=True, use_container_width=True)

col_plot, col_rec = st.columns([2, 1])
with col_plot:
    st.header("Схема горизонтального ствола")
    st.pyplot(fig)
with col_rec:
    st.header("Рекомендации системы")
    if mode == "Закачка (ППД)" and not schedule_df.empty:
        def color_status(val):
            if val == "Открыт": return 'background-color: #d4edda; color: #155724; font-weight: bold'
            elif val == "Закрыт": return 'background-color: #f8d7da; color: #721c24; font-weight: bold'
            return ''
            
        display_cols = ["Интервал", "Соло-режим (ч)", "Совместный режим (ч)", "Статус"]
        styled_df = schedule_df[display_cols].style.map(color_status, subset=['Статус']) \
                                               .format("{:.1f}", subset=["Соло-режим (ч)", "Совместный режим (ч)"])
        st.dataframe(styled_df, hide_index=True, use_container_width=True)
        
        # Метрики под таблицей (Убрана общая закачка)
        st.divider()
        c1, _ = st.columns(2)
        c1.metric("Средняя приёмистость (вход)", f"{metrics_values['avg']} м3/сут")
        
    else:
        st.success("Контроль притока активен.")
        st.text("Пороги срабатывания:\n• Газ: Т < 10°C или Вязк < 0.01 сПз\n• Вода: Вязк < 2.0 сПз")

st.divider()
st.caption("MVP УКПЗ.")
