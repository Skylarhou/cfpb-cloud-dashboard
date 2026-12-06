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
</head>
<body>
<main>
    <span class="badge">CFPB DATA · AWS PROJECT</span>
    <h1>Consumer Complaint<br>Analytics.</h1>
    <p class="subtitle">
        Weekly insights into consumer financial complaints.<br>
        Week starting {{ stats.first_week or 'N/A' }} through {{ stats.last_week or 'N/A' }}
    </p>


    <form method="get" action="/" class="card"
          style="margin-top: 28px;">
        <h2 style="margin-top: 0;">Explore Complaints</h2>
        <p class="detail">
            Filter by week-start date. Each week starts on Monday.
            Leave a date empty to include all dates on that side.
        </p>

        <div style="display: flex; flex-wrap: wrap;
                    gap: 18px; align-items: end;">
            <label>
                <span class="label">From week starting</span><br>
                <input type="date" name="start"
                       value="{{ start_date }}"
                       style="margin-top: 10px; padding: 12px;
                              border: 1px solid #ddd;
                              border-radius: 12px;
                              font: inherit;">
            </label>

            <label>
                <span class="label">Through week starting</span><br>
                <input type="date" name="end"
                       value="{{ end_date }}"
                       style="margin-top: 10px; padding: 12px;
                              border: 1px solid #ddd;
                              border-radius: 12px;
                              font: inherit;">
            </label>


            <label>
                <span class="label">Company</span><br>
                <select name="company" onchange="this.form.requestSubmit()" style="
                    margin-top: 10px; padding: 12px;
                    border: 1px solid #ddd; border-radius: 12px;
                    font: inherit; background: white;
                    width: 240px; max-width: 100%;">
                    <option value="">All companies</option>
                    {% for name in company_options %}
                    <option value="{{ name }}"
                        {% if name == company %}selected{% endif %}>
                        {{ name }}
                    </option>
                    {% endfor %}
                </select>
            </label>

            <label>
                <span class="label">Product</span><br>
                <select name="product" onchange="this.form.requestSubmit()" style="
                    margin-top: 10px; padding: 12px;
                    border: 1px solid #ddd; border-radius: 12px;
                    font: inherit; background: white;
                    width: 240px; max-width: 100%;">
                    <option value="">All products</option>
                    {% for name in product_options %}
                    <option value="{{ name }}"
                        {% if name == product %}selected{% endif %}>
                        {{ name }}
                    </option>
                    {% endfor %}
                </select>
            </label>

            <button type="submit"
                    style="background: #d2ff38; border: 0;
                           border-radius: 24px; padding: 14px 24px;
                           font: inherit; font-weight: bold;
                           cursor: pointer;">
                Apply Filters
            </button>

            <a href="/" style="padding: 14px; color: #7040ad;">
                Reset
            </a>
        </div>

        {% if stats.weeks == 0 %}
        <p class="detail">
            No weekly records match the selected dates.
            Try a different range or click Reset.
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
        summary_table = "public.weekly_company_product"
        summary_where = filtered_where
        summary_values = filter_values
    else:
        summary_table = "public.weekly_overall"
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
                FROM public.weekly_company_product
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
                FROM public.weekly_company_product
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
                FROM public.weekly_company_product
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
                FROM public.weekly_company_product
                WHERE product IS NOT NULL AND product <> ''
                  AND week_start BETWEEN %s AND %s
                  AND (%s::text IS NULL OR company = %s)
                ORDER BY product
            """, [start, end, company or None, company or None])
            product_options = [
                row["product"] for row in cursor.fetchall()
            ]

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
    )

