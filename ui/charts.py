"""Branded Altair chart helpers for the LERCO CMMS dashboard."""
import altair as alt

from ui.theme import CHART_PALETTE


def _style_chart(chart, height, background="transparent"):
    return (
        chart.properties(height=height)
        .configure(background=background)
        .configure_view(fill=background, strokeOpacity=0)
        .configure_axis(
            gridColor="#E4ECDA", domainColor="#C8D8B8", tickColor="#C8D8B8",
            labelColor="#354A39", titleColor="#455338",
            labelFontSize=11, titleFontSize=11, titleFontWeight=700,
        )
        .configure_legend(labelColor="#354A39", titleColor="#24452B",
                          orient="top", title=None)
    )


def render_bar_chart(st, pd, rows, x_col, y_col, color_col=None, height=220,
                     color_domain=None, color_range=None, chart_width=None,
                     bar_size=34, chart_background="transparent",
                     band_padding_inner=None):
    df = pd.DataFrame(rows)
    if df.empty:
        return
    enc = {
        "x": alt.X(f"{x_col}:N", sort=None, title=None,
                   scale=alt.Scale(paddingInner=band_padding_inner, paddingOuter=0.1)
                   if band_padding_inner is not None else alt.Undefined,
                   axis=alt.Axis(labelAngle=0, labelLimit=180, labelPadding=7)),
        "y": alt.Y(f"{y_col}:Q", title=None, stack="zero" if color_col else None),
        "tooltip": [x_col, y_col] + ([color_col] if color_col else []),
    }
    if color_col:
        enc["color"] = alt.Color(
            f"{color_col}:N",
            scale=alt.Scale(domain=color_domain, range=color_range)
            if color_domain and color_range else alt.Scale(range=CHART_PALETTE),
            legend=alt.Legend(title=None, orient="bottom", columns=3,
                              labelLimit=140),
        )
        chart = alt.Chart(df).mark_bar(cornerRadiusTopLeft=5,
                                       cornerRadiusTopRight=5, size=bar_size).encode(**enc)
    else:
        chart = alt.Chart(df).mark_bar(cornerRadiusTopLeft=5,
                                       cornerRadiusTopRight=5,
                                       size=bar_size, color="#8AB851").encode(**enc)
    if x_col == "Department" and color_col == "Status":
        chart_width = chart_width or 520
        height = max(height, 230)
        bar_size = max(bar_size, 46)
        chart = chart.mark_bar(size=bar_size)
    if chart_width:
        chart = chart.properties(width=chart_width)
        st.altair_chart(_style_chart(chart, height, chart_background), width="content")
    else:
        st.altair_chart(_style_chart(chart, height, chart_background), width="stretch")


def render_line_chart(st, pd, rows, x_col, y_col, height=160):
    df = pd.DataFrame(rows)
    if df.empty:
        return
    base = alt.Chart(df).encode(
        x=alt.X(f"{x_col}:N", sort=None, title=None),
        y=alt.Y(f"{y_col}:Q", title=y_col),
        tooltip=[x_col, alt.Tooltip(f"{y_col}:Q", format=".1f")],
    )
    chart = (base.mark_area(color="#8AB851", opacity=.14)
             + base.mark_line(color="#24452B", strokeWidth=2.3)
             + base.mark_point(color="#8AB851", fill="#24452B", size=48))
    st.altair_chart(_style_chart(chart, height), width="stretch")


def render_completion_bar(st, pd, chart_rows, height=135):
    df = pd.DataFrame(chart_rows)
    if df.empty:
        return
    bars = alt.Chart(df).mark_bar(size=30, cornerRadius=4).encode(
        y=alt.Y("Document Type:N", sort=["Work Orders", "Job Cards"],
                title=None, axis=alt.Axis(labelFontSize=12, labelPadding=9)),
        x=alt.X("Percentage:Q", stack="zero", scale=alt.Scale(domain=[0, 100]),
                title="Completion (%)",
                axis=alt.Axis(values=[0, 20, 40, 60, 80, 100],
                              labelExpr="datum.value + '%'")),
        color=alt.Color("Status:N",
                        scale=alt.Scale(domain=["Completed", "Remaining"],
                                        range=["#8AB851", "#E7EFE0"]),
                        legend=alt.Legend(title=None, orient="top")),
        order=alt.Order("Status:N", sort="ascending"),
        tooltip=["Document Type:N", "Status:N", "Count:Q", "Total:Q",
                 alt.Tooltip("Percentage:Q", format=".1f", title="Percentage")],
    )
    labels = alt.Chart(df).mark_text(fontSize=11, fontWeight="bold").encode(
        y=alt.Y("Document Type:N", sort=["Work Orders", "Job Cards"], title=None),
        x=alt.X("Percentage:Q", stack="center"), detail="Status:N",
        text=alt.Text("Percentage:Q", format=".1f"),
        color=alt.condition(alt.datum.Status == "Completed",
                            alt.value("#1B3821"), alt.value("#455338")),
    )
    st.altair_chart(_style_chart(bars + labels, height), width="stretch")
