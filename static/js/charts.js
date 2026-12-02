document.addEventListener("DOMContentLoaded", () => {
    const root = document.getElementById("dashboardRoot");
    if (!root) return;

    const chartData = JSON.parse(root.dataset.chart || "{}");

    // Common Chart.js dark-cosmos styling
    if (typeof Chart !== "undefined") {
        Chart.defaults.color = "#94A3B8";
        Chart.defaults.font.family = "'Nunito', sans-serif";
        Chart.defaults.font.weight = 700;

        // 1. Topic Mastery Bar Chart
        const barCanvas = document.getElementById("topicBarChart");
        if (barCanvas && chartData.topic_labels) {
            new Chart(barCanvas, {
                type: "bar",
                data: {
                    labels: chartData.topic_labels,
                    datasets: [
                        {
                            label: "Average Score (%)",
                            data: chartData.topic_scores,
                            backgroundColor: chartData.topic_colors,
                            borderRadius: 8,
                            maxBarThickness: 44,
                        },
                    ],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { display: false },
                    },
                    scales: {
                        y: {
                            beginAtZero: true,
                            max: 100,
                            grid: { color: "rgba(37, 50, 86, 0.6)" },
                            ticks: { callback: (val) => `${val}%` },
                        },
                        x: {
                            grid: { display: false },
                        },
                    },
                },
            });
        }

        // 2. Recent Quiz Trend Line Chart
        const lineCanvas = document.getElementById("trendLineChart");
        if (lineCanvas && chartData.trend_scores && chartData.trend_scores.length > 0) {
            new Chart(lineCanvas, {
                type: "line",
                data: {
                    labels: chartData.trend_labels,
                    datasets: [
                        {
                            label: "Score (%)",
                            data: chartData.trend_scores,
                            borderColor: "#38BDF8",
                            backgroundColor: "rgba(56, 189, 248, 0.16)",
                            borderWidth: 3,
                            pointBackgroundColor: "#FBBF24",
                            pointBorderColor: "#0B1020",
                            pointBorderWidth: 2,
                            pointRadius: 5,
                            fill: true,
                            tension: 0.3,
                        },
                    ],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { display: false },
                    },
                    scales: {
                        y: {
                            beginAtZero: true,
                            max: 100,
                            grid: { color: "rgba(37, 50, 86, 0.6)" },
                            ticks: { callback: (val) => `${val}%` },
                        },
                        x: {
                            grid: { display: false },
                        },
                    },
                },
            });
        }
    }

    // 3. AI Learning Recommendations Loader
    const adviceBox = document.getElementById("aiAdviceBox");
    const refreshBtn = document.getElementById("refreshAdviceBtn");
    const hasCached = root.dataset.hasCachedAdvice === "true";

    async function loadRecommendations() {
        if (!adviceBox || !refreshBtn) return;
        refreshBtn.disabled = true;
        refreshBtn.textContent = "Analyzing...";

        try {
            const res = await fetch("/dashboard/api/recommendations", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
            });
            const data = await res.json();

            adviceBox.textContent = "";
            const pre = document.createElement("pre");
            pre.className = "advice-text";
            pre.textContent = data.advice || "Keep exploring topics and taking quizzes!";
            adviceBox.appendChild(pre);
        } catch (err) {
            adviceBox.textContent = "Could not load study recommendations right now.";
        } finally {
            refreshBtn.disabled = false;
            refreshBtn.innerHTML = "&#10024; Refresh Advice";
        }
    }

    if (refreshBtn) {
        refreshBtn.addEventListener("click", loadRecommendations);
    }

    if (!hasCached) {
        loadRecommendations();
    }
});