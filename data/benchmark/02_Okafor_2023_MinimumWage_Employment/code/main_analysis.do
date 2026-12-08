* Table 2: two-way fixed effects, standard errors clustered by county
parquet use "data/county_panel.parquet", clear   // ssc install parquet
regress teen_emp_rate min_wage i.county i.year, vce(cluster county)
summarize teen_emp_rate
