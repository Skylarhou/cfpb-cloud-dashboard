import os

import psycopg
from psycopg.rows import dict_row
from datetime import date
from flask import Flask, render_template_string, request, abort, redirect, url_for

app = Flask(__name__)

PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>CFPB Complaint Analytics</title>
    <style>
        * { box-sizing: border-box; }
        body {
            margin: 0;
            background: #eeecf2;
            color: #17151c;
            font-family: Arial, sans-serif;
        }
        main {
            max-width: 1150px;
            margin: 0 auto;
            padding: 64px 28px;
        }
        .badge {
            display: inline-block;
            background: #d2ff38;
            padding: 9px 16px;
            border-radius: 24px;
            font-size: 13px;
            font-weight: bold;
        }
        h1 {
            font-size: clamp(36px, 5vw, 60px);
            line-height: 1.08;
            letter-spacing: -2px;
            margin: 26px 0;
        }
        .subtitle { color: #656170; line-height: 1.7; }
        .cards {
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 20px;
            margin-top: 44px;
        }
        .card {
            background: white;
            border-radius: 24px;
            padding: 28px;
        }
        .label { color: #656170; font-size: 15px; }
        .value {
            font-size: clamp(26px, 3vw, 42px);
            font-weight: bold;
            margin: 22px 0;
            letter-spacing: -1px;
        }
        .purple { color: #9055dc; }
        .detail { color: #656170; font-size: 13px; line-height: 1.6; }
        footer {
            margin-top: 42px;
            color: #656170;
            font-size: 13px;
            line-height: 1.8;
        }
        footer a { color: #7040ad; }
        @media (max-width: 760px) {
            .cards { grid-template-columns: 1fr; }
        }
    </style>

    <style id="filter-layout-style">
        .filter-date-row {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 20px;
            margin-top: 26px;
            padding-bottom: 24px;
            border-bottom: 1px solid #eeecf2;
        }
        .filter-main-row {
            display: grid;
            grid-template-columns:
                minmax(0, 1fr) minmax(0, 1fr) auto;
            gap: 20px;
            align-items: end;
            margin-top: 24px;
        }
        .filter-field {
            display: flex;
            flex-direction: column;
            gap: 10px;
            min-width: 0;
        }
        .filter-field label {
            color: #656170;
            font-size: 14px;
            font-weight: 600;
        }
        .filter-field input,
        .filter-field select {
            width: 100%;
            min-width: 0;
            height: 50px;
            padding: 12px 14px;
            border: 1px solid #dedbe4;
            border-radius: 14px;
            background: white;
            color: #17151c;
            font: inherit;
        }
        .filter-field input[type="search"] {
            background: #f7f5fa;
        }
        .filter-field input:focus,
        .filter-field select:focus {
            outline: 2px solid #9055dc;
            outline-offset: 2px;
        }
        .filter-search-status {
            min-height: 28px;
            line-height: 14px;
            font-size: 12px;
            color: #656170;
        }
        .filter-actions {
            display: flex;
            align-items: center;
            gap: 16px;
            height: 50px;
        }
        .filter-actions button {
            height: 50px;
            padding: 0 24px;
            border: 0;
            border-radius: 25px;
            background: #d2ff38;
            color: #17151c;
            font: inherit;
            font-weight: bold;
            cursor: pointer;
            white-space: nowrap;
        }
        .filter-actions a {
            color: #7040ad;
            font-size: 14px;
        }
        @media (max-width: 760px) {
            .filter-date-row,
            .filter-main-row {
                grid-template-columns: 1fr;
            }
        }
    </style>
</head>
<body>
<main>
    <span class="badge">CFPB DATA · AWS PROJECT</span>
    <h1>Consumer Complaint<br>Analytics.</h1>
    <p class="subtitle">
        Weekly insights into consumer financial complaints.<br>
        
        Selected weeks:
        {{ stats.first_week or 'N/A' }} –
        {{ stats.last_week or 'N/A' }}<br>
        Latest successful data batch:
        {{ latest_successful_date or 'No successful batch recorded' }}

    </p>


    
    <form method="get" action="/" class="card complaint-filters"
          style="margin-top: 28px;">
        <h2 style="margin-top: 0;">Explore Complaints</h2>
        <p class="detail">
            Choose week-start dates, then narrow by company or product.
            Leave dates empty to include the full available period.
        </p>

        <div class="filter-date-row">
            <div class="filter-field">
                <label for="startDate">From week starting</label>
                <input id="startDate" type="date" name="start"
                       value="{{ start_date }}">
            </div>

            <div class="filter-field">
                <label for="endDate">Through week starting</label>
                <input id="endDate" type="date" name="end"
                       value="{{ end_date }}">
            </div>
        </div>

        <div class="filter-main-row">
            <div class="filter-field">
                <label for="companySelect">Company</label>
                <input type="search" id="companySearch"
                       placeholder="Search company..."
                       aria-label="Search company options"
                       autocomplete="off">
                <small id="companySearchStatus"
                       class="filter-search-status"
                       aria-live="polite"></small>
                <select id="companySelect" name="company"
                        onchange="this.form.requestSubmit()">
                    <option value="">All companies</option>
                    {% for name in company_options %}
                    <option value="{{ name }}"
                        {% if name == company %}selected{% endif %}>
                        {{ name }}
                    </option>
                    {% endfor %}
                </select>
            </div>

            <div class="filter-field">
                <label for="productSelect">Product</label>
                <input type="search" id="productSearch"
                       placeholder="Search product..."
                       aria-label="Search product options"
                       autocomplete="off">
                <small id="productSearchStatus"
                       class="filter-search-status"
                       aria-live="polite"></small>
                <select id="productSelect" name="product"
                        onchange="this.form.requestSubmit()">
                    <option value="">All products</option>
                    {% for name in product_options %}
                    <option value="{{ name }}"
                        {% if name == product %}selected{% endif %}>
                        {{ name }}
                    </option>
                    {% endfor %}
                </select>
            </div>

            <div class="filter-actions">
                <button type="submit">Apply Filters</button>
                <a href="/">Reset</a>
            </div>
        </div>

        {% if stats.weeks == 0 %}
        <p class="detail">
            No weekly records match this selection.
            Try another range or click Reset.
        </p>
        {% endif %}
    </form>


    <section class="cards">
        <div class="card">
            <div class="label">Total Complaints</div>
            <div class="value">{{ "{:,}".format(stats.total) }}</div>
            <div class="detail">Across {{ stats.weeks }} weekly records</div>
        </div>
        <div class="card">
            <div class="label">Timely Response Rate</div>
            <div class="value purple">{{ rate }}</div>
            <div class="detail">
                Timely responses divided by all known Yes/No responses
            </div>
        </div>
        <div class="card">
            <div class="label">Date Order Flags</div>
            <div class="value">{{ "{:,}".format(stats.flags) }}</div>
            <div class="detail">
                Records with a company submission date earlier
                than the complaint receipt date
            </div>
        </div>
    </section>


    <section class="card" style="margin-top: 24px;">
        <h2 style="margin-top: 0;">Weekly Complaint Volume</h2>
        <p class="detail">
            Hover over the purple line to see the complaint count
            for each week. Dates represent the Monday starting each week.
        </p>
        <div style="position: relative; height: 360px;">
            <canvas id="weeklyChart"
                    role="img"
                    aria-label="Weekly complaint counts over time"></canvas>
        </div>
        <p id="chartError" class="detail" hidden>
            Chart could not load. Please refresh the page.
        </p>
    </section>

    <script src="https://cdn.jsdelivr.net/npm/chart.js@4"></script>
    <script>
        const weeks = {{ weeks | tojson }};

        if (typeof Chart === "undefined") {
            document.getElementById("chartError").hidden = false;
        } else {
            new Chart(document.getElementById("weeklyChart"), {
                type: "line",
                data: {
                    labels: weeks.map(item => item.week),
                    datasets: [{
                        label: "Complaints",
                        data: weeks.map(item => item.count),
                        borderColor: "#9055dc",
                        backgroundColor: "rgba(144, 85, 220, 0.10)",
                        fill: true,
                        borderWidth: 2,
                        pointRadius: 0,
                        pointHoverRadius: 5,
                        pointHoverBackgroundColor: "#9055dc",
                        tension: 0
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    interaction: {
                        mode: "index",
                        intersect: false
                    },
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            callbacks: {
                                label: context =>
                                    "Complaints: " +
                                    context.parsed.y.toLocaleString("en-US")
                            }
                        }
                    },
                    scales: {
                        x: {
                            grid: { display: false },
                            ticks: {
                                maxTicksLimit: 8,
                                maxRotation: 0
                            },
                            title: {
                                display: true,
                                text: "Week starting"
                            }
                        },
                        y: {
                            beginAtZero: true,
                            title: {
                                display: true,
                                text: "Complaint count"
                            }
                        }
                    }
                }
            });
        }
    </script>


    <style>
        .breakdowns {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 24px;
            margin-top: 24px;
        }
        .breakdowns .card { min-width: 0; }
        @media (max-width: 900px) {
            .breakdowns { grid-template-columns: 1fr; }
        }
    </style>

    <section class="breakdowns">
        <div class="card">
            <h2 style="margin-top: 0;">Top 10 Companies</h2>
            <p class="detail">
                Companies with the most complaints in the selected period.
                Hover over a bar to see the full name and count.
            </p>
            {% if companies %}
            <div style="position: relative; height: 420px;">
                <canvas id="companyChart"
                        role="img"
                        aria-label="Top companies by complaint count"></canvas>
            </div>
            {% else %}
            <p class="detail">No company data for this period.</p>
            {% endif %}
        </div>

        <div class="card">
            <h2 style="margin-top: 0;">Top 10 Products</h2>
            <p class="detail">
                Financial products with the most complaints
                in the selected period.
            </p>
            {% if products %}
            <div style="position: relative; height: 420px;">
                <canvas id="productChart"
                        role="img"
                        aria-label="Top products by complaint count"></canvas>
            </div>
            {% else %}
            <p class="detail">No product data for this period.</p>
            {% endif %}
        </div>
    </section>

    <p class="detail">
        Counts reflect reported complaints.
        Company size and market share affect comparisons.
    </p>
    <p id="breakdownError" class="detail" hidden>
        Ranking charts could not load. Please refresh the page.
    </p>

    <script>
        const rankings = [
            {
                id: "companyChart",
                rows: {{ companies | tojson }},
                color: "#9055dc"
            },
            {
                id: "productChart",
                rows: {{ products | tojson }},
                color: "#7040ad"
            }
        ];

        if (typeof Chart === "undefined") {
            document.getElementById("breakdownError").hidden = false;
        } else {
            for (const ranking of rankings) {
                const canvas = document.getElementById(ranking.id);
                if (!canvas) continue;

                new Chart(canvas, {
                    type: "bar",
                    data: {
                        labels: ranking.rows.map(row => row.label),
                        datasets: [{
                            label: "Complaints",
                            data: ranking.rows.map(row => row.count),
                            backgroundColor: ranking.color,
                            hoverBackgroundColor: "#b4db2c",
                            borderRadius: 5
                        }]
                    },
                    options: {
                        indexAxis: "y",
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {
                            legend: { display: false },
                            tooltip: {
                                callbacks: {
                                    label: context =>
                                        "Complaints: " +
                                        context.parsed.x.toLocaleString("en-US")
                                }
                            }
                        },
                        scales: {
                            x: {
                                beginAtZero: true,
                                ticks: { maxTicksLimit: 4 },
                                title: {
                                    display: true,
                                    text: "Complaint count"
                                }
                            },
                            y: {
                                grid: { display: false },
                                ticks: {
                                    autoSkip: false,
                                    callback: function(value) {
                                        const label = this.getLabelForValue(value);
                                        return label.length > 26
                                            ? label.slice(0, 25) + "…"
                                            : label;
                                    }
                                }
                            }
                        }
                    }
                });
            }
        }
    </script>


    <section id="anomaly-monitoring" class="card"
             style="margin-top: 24px;">
        <h2 style="margin-top: 0;">Anomaly Monitoring</h2>

        <p class="detail">
            Historical results. Automatic pipeline updates are planned.<br>
            Analysis level:
            <strong>
                {{ 'Overall' if anomaly.level == 'overall'
                   else 'Company–Product' }}
            </strong>.<br>
            Company–product monitoring covers the selected Top 30
            combinations. Counts below represent weekly observations.
        </p>

        {% if anomaly.coverage.records == 0 %}
            <p><strong>Outside monitoring coverage</strong></p>
            <p class="detail">
                This selection has no records in the anomaly dataset.
            </p>
        {% else %}
            <p class="detail">
                Available week-start dates for this scope:
                {{ anomaly.coverage.first_week }}
                to {{ anomaly.coverage.last_week }}.
            </p>

            {% if anomaly.missing %}
            <p class="detail">
                {{ anomaly.missing }} week(s) in the main chart
                have no anomaly observations for this scope.
                Detection coverage may be partial.
            </p>
            {% endif %}

            {% if anomaly.counts.total == 0 %}
                <p><strong>
                    No anomaly observations in the selected date range.
                </strong></p>
            {% else %}
                <div style="display: flex; flex-wrap: wrap;
                            gap: 32px; margin: 28px 0;">
                    <div>
                        <span class="label">
                            Flagged Weekly Observations
                        </span>
                        <div class="value purple">
                            {{ '{:,}'.format(anomaly.counts.alerts) }}
                        </div>
                    </div>
                    <div>
                        <span class="label">Scored Observations</span>
                        <div class="value">
                            {{ '{:,}'.format(anomaly.counts.scored) }}
                        </div>
                    </div>
                    <div>
                        <span class="label">Not Scored</span>
                        <div class="value">
                            {{ '{:,}'.format(anomaly.counts.unscored) }}
                        </div>
                    </div>
                </div>

                <form method="get" action="/#anomaly-monitoring">
                    <input type="hidden" name="start"
                           value="{{ start_date }}">
                    <input type="hidden" name="end"
                           value="{{ end_date }}">
                    <input type="hidden" name="company"
                           value="{{ company }}">
                    <input type="hidden" name="product"
                           value="{{ product }}">

                    <label class="label">
                        Show
                        <select name="anomaly_view"
                                onchange="this.form.requestSubmit()"
                                style="padding: 10px;
                                       border: 1px solid #ddd;
                                       border-radius: 12px;
                                       font: inherit;">
                            <option value="alerts"
                                {% if anomaly.view == 'alerts' %}
                                    selected
                                {% endif %}>
                                Anomaly alerts only
                            </option>
                            <option value="all"
                                {% if anomaly.view == 'all' %}
                                    selected
                                {% endif %}>
                                All monitored observations
                            </option>
                        </select>
                    </label>
                </form>

                <p class="detail">
                    {{ '{:,}'.format(anomaly.total_rows) }}
                    matching observations.
                    Page {{ anomaly.page }} of {{ anomaly.pages }}.
                </p>

                <div style="overflow-x: auto;">
                    <table style="width: 100%;
                                  border-collapse: collapse;
                                  text-align: left;
                                  font-size: 14px;">
                        <thead>
                            <tr style="background: #eeecf2;">
                                {% for title in [
                                    'Week Starting', 'Company',
                                    'Product', 'Actual Count',
                                    '8-Week Mean', 'Z-score', 'Status'
                                ] %}
                                <th style="padding: 12px;
                                           white-space: nowrap;">
                                    {{ title }}
                                </th>
                                {% endfor %}
                            </tr>
                        </thead>
                        <tbody>
                            {% for row in anomaly.rows %}
                            <tr style="border-bottom:
                                       1px solid #eeecf2;">
                                <td style="padding: 12px;
                                           white-space: nowrap;">
                                    {{ row.week_start }}
                                </td>
                                <td style="padding: 12px;">
                                    {{ row.company or
                                       ('All companies'
                                        if anomaly.level == 'overall'
                                        else 'N/A') }}
                                </td>
                                <td style="padding: 12px;">
                                    {{ row.product or
                                       ('All products'
                                        if anomaly.level == 'overall'
                                        else 'N/A') }}
                                </td>
                                <td style="padding: 12px;">
                                    {{ '{:,}'.format(
                                        row.complaint_count
                                    ) }}
                                </td>
                                <td style="padding: 12px;">
                                    {{ '{:,.1f}'.format(
                                        row.baseline_count
                                    ) if row.baseline_count is not none
                                      else 'N/A' }}
                                </td>
                                <td style="padding: 12px;">
                                    {{ '{:.2f}'.format(
                                        row.anomaly_score
                                    ) if row.anomaly_score is not none
                                      else 'N/A' }}
                                </td>
                                <td style="padding: 12px;
                                           white-space: nowrap;">
                                    {{ 'Anomaly Alert'
                                       if row.is_anomaly
                                       else ('Not Scored'
                                             if row.anomaly_score is none
                                             else 'Not Flagged') }}
                                </td>
                            </tr>
                            {% else %}
                            <tr>
                                <td colspan="7" style="padding: 18px;">
                                    No matching alerts. Select all
                                    monitored observations to inspect
                                    scored and unscored records.
                                </td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>
                </div>

                <div style="display: flex; gap: 24px;
                            margin: 20px 0;">
                    {% if anomaly.page > 1 %}
                    <a style="color: #7040ad;"
                       href="{{ url_for(
                           'home',
                           start=start_date,
                           end=end_date,
                           company=company,
                           product=product,
                           anomaly_view=anomaly.view,
                           anomaly_page=anomaly.page-1
                       ) }}#anomaly-monitoring">
                        Previous
                    </a>
                    {% endif %}

                    {% if anomaly.page < anomaly.pages %}
                    <a style="color: #7040ad;"
                       href="{{ url_for(
                           'home',
                           start=start_date,
                           end=end_date,
                           company=company,
                           product=product,
                           anomaly_view=anomaly.view,
                           anomaly_page=anomaly.page+1
                       ) }}#anomaly-monitoring">
                        Next
                    </a>
                    {% endif %}
                </div>
            {% endif %}
        {% endif %}

        <p class="detail">
            Rolling Z-score compares a week's count with the
            preceding eight weeks. Flags use the stored is_anomaly
            result: Z-score ≥ 3, baseline mean ≥ 5, excess count ≥ 10,
            eight historical weeks and positive standard deviation.
            Z-scores describe statistical deviation.
            They are not risk probabilities.
        </p>
    </section>


    <script>
        for (const field of ["company", "product"]) {
            const search = document.getElementById(field + "Search");
            const status = document.getElementById(
                field + "SearchStatus"
            );
            const select = document.querySelector(
                'select[name="' + field + '"]'
            );

            const originalOptions = Array.from(
                select.options,
                option => ({
                    label: option.text,
                    value: option.value
                })
            );

            search.addEventListener("input", () => {
                const keyword = search.value.trim().toLowerCase();
                const selected = select.value;

                const matches = originalOptions.filter(
                    option =>
                        option.value !== "" &&
                        option.label.toLowerCase().includes(keyword)
                );

                const visibleOptions = originalOptions.filter(
                    option =>
                        option.value === "" ||
                        option.value === selected ||
                        option.label.toLowerCase().includes(keyword)
                );

                const fragment = document.createDocumentFragment();

                for (const option of visibleOptions) {
                    fragment.appendChild(new Option(
                        option.label,
                        option.value,
                        false,
                        option.value === selected
                    ));
                }

                select.replaceChildren(fragment);

                if (!keyword) {
                    status.textContent = "";
                } else if (matches.length === 0) {
                    status.textContent =
                        "No matches. Current selection is retained.";
                } else {
                    status.textContent =
                        matches.length +
                        " matching options. Choose from the list below.";
                }
            });

            search.addEventListener("keydown", event => {
                if (event.key === "Enter") {
                    event.preventDefault();
                    select.focus();
                }
            });
        }
    </script>

    <footer>
        Source:
        <a href="https://www.consumerfinance.gov/data-research/consumer-complaints/">
            CFPB Consumer Complaint Database
        </a><br>
        Complaints do not establish legal violations.
        Date order flags indicate a data quality issue.
    </footer>
</main>
</body>
</html>
"""



def load_anomalies(cursor, start, end, company, product, view, page, weeks):
    level = "company_product" if company or product else "overall"
    conditions = ["analysis_level = %s"]
    values = [level]

    if company:
        conditions.append("company = %s")
        values.append(company)

    if product:
        conditions.append("product = %s")
        values.append(product)

    scope = " AND ".join(conditions)
    table = "replay.weekly_anomaly_scores"

    cursor.execute(f"""
        SELECT COUNT(*) AS records,
               MIN(week_start) AS first_week,
               MAX(week_start) AS last_week
        FROM {table}
        WHERE {scope}
    """, values)
    coverage = cursor.fetchone()

    filtered = scope + " AND week_start BETWEEN %s AND %s"
    filtered_values = values + [start, end]

    cursor.execute(f"""
        SELECT COUNT(*) AS total,
               COUNT(*) FILTER (
                   WHERE is_anomaly IS TRUE
               ) AS alerts,
               COUNT(*) FILTER (
                   WHERE anomaly_score IS NOT NULL
               ) AS scored,
               COUNT(*) FILTER (
                   WHERE anomaly_score IS NULL
               ) AS unscored,
               ARRAY_AGG(DISTINCT week_start) AS observed_weeks
        FROM {table}
        WHERE {filtered}
    """, filtered_values)
    counts = cursor.fetchone()

    observed = {
        day.isoformat()
        for day in counts["observed_weeks"] or []
    }
    missing = sum(row["week"] not in observed for row in weeks)

    view = "all" if view == "all" else "alerts"
    total_rows = counts["total"] if view == "all" else counts["alerts"]
    pages = max(1, (total_rows + 24) // 25)

    try:
        page = max(1, min(int(page), pages))
    except (ValueError, TypeError):
        page = 1

    row_filter = filtered
    if view == "alerts":
        row_filter += " AND is_anomaly IS TRUE"

    cursor.execute(f"""
        SELECT week_start, company, product, segment,
               complaint_count, baseline_count, anomaly_score,
               history_weeks, is_anomaly
        FROM {table}
        WHERE {row_filter}
        ORDER BY week_start DESC,
                 anomaly_score DESC NULLS LAST,
                 company NULLS FIRST,
                 product NULLS FIRST,
                 segment
        LIMIT 25 OFFSET %s
    """, filtered_values + [(page - 1) * 25])
    rows = cursor.fetchall()

    return dict(
        level=level,
        coverage=coverage,
        counts=counts,
        missing=missing,
        view=view,
        page=page,
        pages=pages,
        total_rows=total_rows,
        rows=rows,
    )

@app.route("/")
def home():
    start_date = request.args.get("start", "")
    end_date = request.args.get("end", "")
    company = request.args.get("company", "")
    product = request.args.get("product", "")

    try:
        start = date.fromisoformat(start_date) if start_date else date.min
        end = date.fromisoformat(end_date) if end_date else date.max
    except ValueError:
        abort(400, description="Please enter valid dates.")

    if start > end:
        abort(400, description="The start date must be before the end date.")

    conditions = ["week_start BETWEEN %s AND %s"]
    filter_values = [start, end]

    if company:
        conditions.append("company = %s")
        filter_values.append(company)

    if product:
        conditions.append("product = %s")
        filter_values.append(product)

    filtered_where = " AND ".join(conditions)

    if company or product:
        summary_table = "replay.weekly_company_product"
        summary_where = filtered_where
        summary_values = filter_values
    else:
        summary_table = "replay.weekly_overall"
        summary_where = "week_start BETWEEN %s AND %s"
        summary_values = [start, end]

    with psycopg.connect(
        host="cfpb-db.cbkokwqu6bso.us-east-1.rds.amazonaws.com",
        port=5432,
        dbname="cfpb",
        user="cfpb_reader",
        password=os.environ["DB_PASSWORD"],
        sslmode="require",
        connect_timeout=10,
        options="-c statement_timeout=15000",
        row_factory=dict_row,
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT MAX(batch_date) AS last_successful_date
                FROM replay.pipeline_runs
                WHERE status = %s
            """, ["success"])
            latest_successful_date = (
                cursor.fetchone()["last_successful_date"]
            )
            # Table names and SQL clauses come from fixed strings above.
            # All user-selected values use SQL parameters.
            cursor.execute(f"""
                SELECT
                    COUNT(DISTINCT week_start) AS weeks,
                    MIN(week_start) AS first_week,
                    MAX(week_start) AS last_week,
                    COALESCE(SUM(complaint_count), 0) AS total,
                    COALESCE(SUM(timely_yes_count), 0) AS timely_yes,
                    COALESCE(SUM(timely_no_count), 0) AS timely_no,
                    COALESCE(SUM(date_order_flag_count), 0) AS flags
                FROM {summary_table}
                WHERE {summary_where}
            """, summary_values)
            stats = cursor.fetchone()

            cursor.execute(f"""
                SELECT
                    week_start,
                    SUM(complaint_count) AS complaint_count
                FROM {summary_table}
                WHERE {summary_where}
                GROUP BY week_start
                ORDER BY week_start
            """, summary_values)
            weeks = [
                {
                    "week": row["week_start"].isoformat(),
                    "count": int(row["complaint_count"]),
                }
                for row in cursor.fetchall()
            ]

            cursor.execute(f"""
                SELECT
                    COALESCE(NULLIF(company, ''), 'Unknown company') AS label,
                    SUM(complaint_count) AS count
                FROM replay.weekly_company_product
                WHERE {filtered_where}
                GROUP BY 1
                ORDER BY count DESC, label
                LIMIT 10
            """, filter_values)
            companies = [
                {"label": row["label"], "count": int(row["count"])}
                for row in cursor.fetchall()
            ]

            cursor.execute(f"""
                SELECT
                    COALESCE(NULLIF(product, ''), 'Unknown product') AS label,
                    SUM(complaint_count) AS count
                FROM replay.weekly_company_product
                WHERE {filtered_where}
                GROUP BY 1
                ORDER BY count DESC, label
                LIMIT 10
            """, filter_values)
            products = [
                {"label": row["label"], "count": int(row["count"])}
                for row in cursor.fetchall()
            ]

            cursor.execute("""
                SELECT DISTINCT company
                FROM replay.weekly_company_product
                WHERE company IS NOT NULL AND company <> ''
                  AND week_start BETWEEN %s AND %s
                  AND (%s::text IS NULL OR product = %s)
                ORDER BY company
            """, [start, end, product or None, product or None])
            company_options = [
                row["company"] for row in cursor.fetchall()
            ]

            cursor.execute("""
                SELECT DISTINCT product
                FROM replay.weekly_company_product
                WHERE product IS NOT NULL AND product <> ''
                  AND week_start BETWEEN %s AND %s
                  AND (%s::text IS NULL OR company = %s)
                ORDER BY product
            """, [start, end, company or None, company or None])
            product_options = [
                row["product"] for row in cursor.fetchall()
            ]
            anomaly = load_anomalies(
                cursor, start, end, company, product,
                request.args.get("anomaly_view", "alerts"),
                request.args.get("anomaly_page", "1"), weeks,
            )

    invalid_company = bool(company) and company not in company_options
    invalid_product = bool(product) and product not in product_options

    if invalid_company or invalid_product:
        return redirect(url_for(
            "home",
            start=start_date,
            end=end_date,
            company="" if invalid_company else company,
            product="" if invalid_product else product,
        ))

    known_responses = stats["timely_yes"] + stats["timely_no"]
    rate = (
        f'{stats["timely_yes"] / known_responses:.1%}'
        if known_responses else "N/A"
    )

    return render_template_string(
        PAGE,
        stats=stats,
        rate=rate,
        weeks=weeks,
        companies=companies,
        products=products,
        start_date=start_date,
        end_date=end_date,
        company=company,
        product=product,
        company_options=company_options,
        product_options=product_options,
        anomaly=anomaly,
        latest_successful_date=latest_successful_date,
    )

