# Training-only feature study

Run: T25-20261115T154833023580Z. See run_manifest.json, study_config.json and fold_cases.jsonl for provenance.

Baseline out-of-fold accuracy 91.1429%, macro-F1 0.901847, FAR 152/3500, malicious recall 90.0171%, coverage 85.9286%, mean predictive entropy 0.682060 bits.

Three stratified folds inside medium_train, not final-test evaluation. All imputers fitted within fold. Parameters match T11; this is conditional exploratory analysis, not nested hyperparameter-selection evaluation. Entropy uses uncalibrated probabilities. Negative changes are retained. Fold/repeat SD is descriptive, not a confidence interval.

## Marginal mutual information

Numeric summaries and missing indicators are ranked separately. MI estimates overlap and must not be summed into joint information. Shuffled-label MI is a diagnostic reference, not a significance test.

| Feature | MI bits | Shuffled-label bits | Fold SD bits |
|---|---:|---:|---:|
| raw_sources.node_or_neighbor_query.monitored_node_report.queue_drop_percent::value | 0.414297 | 0.000000 | 0.014408 |
| raw_sources.watchdog_direct_observation.packets_overheard_forwarded::value | 0.394066 | 0.073069 | 0.003993 |
| raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples::max | 0.350146 | 0.005772 | 0.017748 |
| raw_sources.other_watchdog_query.downstream_received_counter::value | 0.332736 | 0.081161 | 0.006400 |
| raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms::value | 0.307136 | 0.001579 | 0.010697 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_forwarded::min | 0.302974 | 0.077933 | 0.006160 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_forwarded::max | 0.297452 | 0.078960 | 0.006231 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_forwarded::mean | 0.246790 | 0.003891 | 0.011690 |
| raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples::min | 0.170241 | 0.004389 | 0.014298 |
| raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg::observed_total_heading_change_deg | 0.143138 | 0.003958 | 0.017631 |
| raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples::mean | 0.136734 | 0.013252 | 0.008939 |
| raw_sources.watchdog_direct_observation.observed_route_change_count::value | 0.128138 | 0.002182 | 0.003788 |
| raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples::mean | 0.106488 | 0.003501 | 0.015300 |
| raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples::mean | 0.091121 | 0.009985 | 0.010751 |
| raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples::max | 0.082262 | 0.011274 | 0.006437 |
| raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples::mean | 0.076643 | 0.011297 | 0.009333 |
| raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples::min | 0.075660 | 0.000000 | 0.010251 |
| raw_sources.other_watchdog_query.upstream_sent_counter::value | 0.074539 | 0.075524 | 0.007862 |
| raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples::min | 0.073756 | 0.008732 | 0.007784 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_received::min | 0.073260 | 0.071307 | 0.003672 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_received::max | 0.072217 | 0.071769 | 0.003656 |
| raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples::max | 0.070047 | 0.000000 | 0.003121 |
| raw_sources.watchdog_direct_observation.packets_overheard_received::value | 0.064379 | 0.058280 | 0.004046 |
| raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples::min | 0.062979 | 0.002085 | 0.003301 |
| raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples::max | 0.058273 | 0.006243 | 0.010233 |
| raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps::max | 0.014286 | 0.005726 | 0.012680 |
| raw_sources.other_watchdog_query.watchdog_reports[].avg_rssi_from_monitored_node_dbm::min | 0.010643 | 0.007799 | 0.003779 |
| raw_sources.other_watchdog_query.watchdog_reports[].avg_rssi_from_monitored_node_dbm::max | 0.006282 | 0.003568 | 0.006074 |
| raw_sources.other_watchdog_query.watchdog_reports[].avg_rssi_from_monitored_node_dbm::mean | 0.006159 | 0.006296 | 0.008124 |
| raw_sources.other_watchdog_query.watchdog_reports[].report_age_s::mean | 0.004603 | 0.000000 | 0.002995 |
| raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps::min | 0.004476 | 0.007838 | 0.003144 |
| raw_sources.other_watchdog_query.watchdog_reports[].report_age_s::min | 0.003870 | 0.003393 | 0.001169 |
| raw_sources.other_watchdog_query.watchdog_reports[].report_age_s::max | 0.003573 | 0.003437 | 0.000632 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_received::mean | 0.002036 | 0.009510 | 0.001656 |
| window.duration_s::value | 0.001758 | 0.001449 | 0.000244 |
| raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg::circular_mean_deg | 0.001344 | 0.001384 | 0.002328 |
| raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps::mean | 0.000846 | 0.000000 | 0.001465 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_received::mean::missing | 0.000402 | 0.000204 | 0.000309 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_received::min::missing | 0.000402 | 0.000204 | 0.000309 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_received::max::missing | 0.000402 | 0.000204 | 0.000309 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_forwarded::mean::missing | 0.000402 | 0.000204 | 0.000309 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_forwarded::min::missing | 0.000402 | 0.000204 | 0.000309 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_forwarded::max::missing | 0.000402 | 0.000204 | 0.000309 |
| raw_sources.other_watchdog_query.watchdog_reports[].avg_rssi_from_monitored_node_dbm::mean::missing | 0.000402 | 0.000204 | 0.000309 |
| raw_sources.other_watchdog_query.watchdog_reports[].avg_rssi_from_monitored_node_dbm::min::missing | 0.000402 | 0.000204 | 0.000309 |
| raw_sources.other_watchdog_query.watchdog_reports[].avg_rssi_from_monitored_node_dbm::max::missing | 0.000402 | 0.000204 | 0.000309 |
| raw_sources.other_watchdog_query.watchdog_reports[].report_age_s::mean::missing | 0.000402 | 0.000204 | 0.000309 |
| raw_sources.other_watchdog_query.watchdog_reports[].report_age_s::min::missing | 0.000402 | 0.000204 | 0.000309 |
| raw_sources.other_watchdog_query.watchdog_reports[].report_age_s::max::missing | 0.000402 | 0.000204 | 0.000309 |
| raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms::value::missing | 0.000340 | 0.000277 | 0.000000 |

## Source-group permutation

Mean changes across three held-out folds and five seeded repeats. Joint row permutation preserves the group's internal summaries and missingness but can break relationships with other evidence.

| Group | Macro-F1 loss | Fold/repeat SD | Entropy increase bits |
|---|---:|---:|---:|
| all_queue | +0.310880 | 0.010783 | +0.367791 |
| raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples | +0.186691 | 0.007908 | +0.277177 |
| all_forwarding_counts | +0.171662 | 0.008164 | +0.254416 |
| raw_sources.node_or_neighbor_query.monitored_node_report.queue_drop_percent | +0.155554 | 0.025959 | +0.334794 |
| raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms | +0.118415 | 0.011789 | +0.264416 |
| raw_sources.watchdog_direct_observation.packets_overheard_forwarded | +0.063368 | 0.010804 | +0.260193 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_forwarded | +0.059899 | 0.006677 | +0.245661 |
| all_neighbor_reports | +0.053161 | 0.009612 | +0.260123 |
| all_mobility | +0.046679 | 0.004517 | +0.135827 |
| all_radio | +0.028199 | 0.007024 | +0.186783 |
| raw_sources.other_watchdog_query.downstream_received_counter | +0.026552 | 0.008396 | +0.216935 |
| raw_sources.watchdog_direct_observation.observed_route_change_count | +0.020914 | 0.004250 | +0.061175 |
| raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg | +0.019966 | 0.003599 | +0.100656 |
| raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples | +0.013927 | 0.003766 | +0.097649 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_received | +0.007755 | 0.003175 | +0.042586 |
| raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples | +0.005663 | 0.003710 | +0.075062 |
| raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples | +0.005071 | 0.002807 | +0.080093 |
| raw_sources.other_watchdog_query.upstream_sent_counter | +0.001715 | 0.002044 | +0.019259 |
| raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps | +0.001539 | 0.001459 | +0.001731 |
| raw_sources.watchdog_direct_observation.packets_overheard_received | +0.001203 | 0.002696 | +0.020270 |
| window.duration_s | -0.000438 | 0.000888 | +0.000232 |
| raw_sources.other_watchdog_query.watchdog_reports[].avg_rssi_from_monitored_node_dbm | -0.000527 | 0.002037 | +0.003259 |
| raw_sources.other_watchdog_query.watchdog_reports[].report_age_s | -0.001106 | 0.001343 | +0.002565 |

## Removal and retraining

Changes compare pooled predictions for the same 7,000 out-of-fold cases. Source fields remove all their summaries and any associated imputer indicators. Bundle comparisons overlap and their importance cannot be added.

| Removed group | Macro-F1 loss | Fold delta SD | Entropy increase bits | FAR change pp | Recall loss pp |
|---|---:|---:|---:|---:|---:|
| all_queue | +0.097449 | 0.004718 | +0.175852 | +1.171 | +5.955 |
| raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples | +0.036359 | 0.004924 | +0.092954 | +1.086 | +1.457 |
| raw_sources.node_or_neighbor_query.monitored_node_report.queue_drop_percent | +0.031200 | 0.002740 | +0.057144 | +0.400 | +1.200 |
| all_forwarding_counts | +0.027540 | 0.008677 | +0.093297 | +8.657 | -3.171 |
| raw_sources.watchdog_direct_observation.avg_forwarding_delay_ms | +0.027016 | 0.005624 | +0.053594 | +0.543 | +0.214 |
| all_mobility | +0.022028 | 0.005583 | +0.015372 | +0.371 | +1.114 |
| raw_sources.watchdog_direct_observation.observed_route_change_count | +0.009971 | 0.002192 | +0.016935 | +0.371 | +0.043 |
| raw_sources.protocol_message.advertised_mobility_window.heading_samples_deg | +0.007888 | 0.002108 | +0.017045 | +0.257 | +0.257 |
| all_radio | +0.007689 | 0.003341 | -0.019394 | -0.200 | +0.428 |
| raw_sources.watchdog_direct_observation.watchdog_measured_rssi_from_node_dbm_samples | +0.006648 | 0.003574 | +0.014319 | +0.143 | +0.257 |
| raw_sources.watchdog_direct_observation.packets_overheard_forwarded | +0.006048 | 0.007743 | +0.017308 | +0.800 | -0.214 |
| raw_sources.other_watchdog_query.downstream_received_counter | +0.002345 | 0.005321 | +0.009884 | +0.371 | +0.171 |
| raw_sources.other_watchdog_query.upstream_sent_counter | +0.002138 | 0.004833 | +0.004167 | +0.086 | -0.600 |
| raw_sources.node_or_neighbor_query.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples | +0.001390 | 0.005148 | +0.012347 | +0.057 | -0.043 |
| raw_sources.watchdog_direct_observation.packets_overheard_received | +0.001333 | 0.003379 | +0.006275 | +0.057 | +0.043 |
| window.duration_s | -0.000361 | 0.004707 | +0.002795 | -0.114 | -0.214 |
| raw_sources.node_or_neighbor_query.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples | -0.000464 | 0.002391 | +0.017826 | -0.086 | -0.257 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_received | -0.001502 | 0.009599 | +0.000846 | +0.257 | -0.386 |
| raw_sources.other_watchdog_query.watchdog_reports[].avg_rssi_from_monitored_node_dbm | -0.001766 | 0.004821 | -0.008142 | -0.086 | -0.600 |
| raw_sources.other_watchdog_query.watchdog_reports[].report_age_s | -0.002299 | 0.002038 | -0.006365 | -0.229 | -0.257 |
| raw_sources.protocol_message.advertised_mobility_window.speed_samples_mps | -0.002305 | 0.004575 | +0.007947 | -0.057 | -0.600 |
| raw_sources.other_watchdog_query.watchdog_reports[].packets_overheard_forwarded | -0.004657 | 0.007860 | +0.009090 | -0.057 | -1.114 |
| all_neighbor_reports | -0.005174 | 0.007909 | -0.076439 | -0.171 | -1.114 |

No feature subset was promoted. Any shortlist must be explicitly compared on validation before T13; T11's fitted model, evidence tools and arbiter remain unchanged. Internal folds are row-stratified, so they do not establish generalization to unseen relays. This experiment does not measure agent uncertainty or prove which observations cause malicious behavior.
