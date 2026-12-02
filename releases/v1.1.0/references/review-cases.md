# Review cases for claim and evidence alignment

All twenty cases are synthetic practice excerpts. Each exercise asks for the claim in the third column. Use the last column to confirm scope or decide what evidence is still needed. Supply a locator from the actual input at run time.

| Evidence excerpt | Extraction request | Example atomic assertion | Review decision |
|---|---|---|---|
| At 20 °C, Filter Q removed 12% of the dye and reduced turbidity by 4 NTU. | Extract dye removal. | At 20 °C, Filter Q removed 12% of dye. | Turbidity is a second outcome. |
| At 20 °C, Filter Q removed 12% of the dye and reduced turbidity by 4 NTU. | Extract turbidity. | At 20 °C, Filter Q reduced turbidity by 4 NTU. | Keep the absolute unit. |
| On test Z, Pipe A and Pipe B reduced loss by 8% and 2%, respectively. | Extract the result for Pipe B. | Pipe B reduced loss by 2% on test Z. | Check the ordering of methods and values. |
| Relative to a steel shim, a copper shim gave lower resistance at the same pressure. | Record the comparison. | At equal pressure, the copper shim had lower resistance than the steel shim. | Subject is copper, comparator is steel. |
| The confidence interval for velocity change was −0.4 to 0.5 m/s and included zero. | Record the interval. | The velocity-change interval included zero. | Preserve the interval when required. There is no basis here for equivalence. |
| Peak intensity fell by 5 percentage points on the normalized scale. | Record the magnitude. | Peak intensity fell by 5 percentage points on the normalized scale. | Percentage points preserve the absolute scale. |
| The device ran 2.0× faster on simulated traces. | Extract the performance result. | The device ran 2.0× faster on simulated traces. | Retain the multiplier and the scope. |
| Rate drift was −8e-3 s⁻¹ after equilibration. | State the drift. | After equilibration, rate drift was −0.008 s⁻¹. | Compare scientific notation and sign. |
| Method K did not improve recall on the external set. | Extract the null finding. | Method K showed no improvement in recall on the external set. | Include the negation and the external set. |
| Warmer vessels were associated with more evaporation in field records. | Extract association. | In field records, warmer vessels were associated with more evaporation. | Preserve the observational scope and direction. |
| Treatment X may reduce the bias when the prior is uniform. | Extract the conclusion. | With a uniform prior, Treatment X may reduce bias. | Keep the hedge and the condition. |
| In the dry run, the sensor detected 9 faults. No wet run was performed. | Extract dry-run performance. | The sensor detected 9 faults in the dry run. | The wet condition is an untested setting. |
| 页 4：在 3 A 时样机甲的温升为 8 K。 | 提取温升。 | 样机甲在 3 A 时温升为 8 K。 | 保留电流和温升单位。 |
| 误差在室内降低 6%，室外没有可辨别的变化。 | 提取室外结果。 | 室外条件下误差无可辨别的变化。 | 同时保留地点和否定表达。 |
| 表头为通量（L/min）。短管行 4.5，长管行 3.2。 | 提取长管通量。 | 表中长管通量为 3.2 L/min。 | 同时采集行标签、列标题和数值。 |
| Figure 2b shows predictions in dashed lines and measurements in circles. The measured peak lies near 30 °C. | Extract measured peak. | Figure 2b places the measured peak near 30 °C. | Keep the approximation and use the measurement legend. |
| Page 2 defines the calibration set. Page 7 reports the 0.2 mm result on that set. | Extract the calibration result. | The reported result on the calibration set was 0.2 mm. | Cite the result and antecedent together. |
| Results gives a 14% saving. The accessible supplement lists 11% for the same configuration. | Verify the saving. | Results reports a 14% saving for the stated configuration. | Flag the discrepancy and cite both locations. |
| The methods report 20 repeated readings from 5 devices. | Extract number of devices. | The study measured five devices. | Keep device count distinct from repeated readings. |
| 页 6：降低入口流速后，压降从 15 Pa 变为 10 Pa，仅在直管中测试。 | 提取试验结论。 | 在直管试验中，降低入口流速后压降从 15 Pa 降至 10 Pa。 | 两个数描述同一指标的前后对比。 |
