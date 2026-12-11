# Choosing the condition that stands behind the risk margin

```
arm                            solves   insert   reopt   nothing  plan moves   mean cost   below p_ref  below p_min  missed alarms   max (median) wait
```
```
interval5 only                   1248      665     490       93        1141         2531         52.0          0.0             0           6 (2)
```
```
margin only                       285      138      55       92         188        10003        900.9          0.0             0        122 (17)
```
```
margin+drift2                     435      159     143      133         564         9773        863.5          0.0             0        122 (16)
```
```
margin+drift3                     310      140      77       93         269         9912        889.0          0.0             0        122 (17)
```
```
margin+interval10                1052      636     233      183         949         2858         45.5          0.0             0          12 (4)
```
```
margin+interval10+insert         1085      180     649      256        2461         2669         32.7          0.0             0          28 (3)
```
```
margin+interval3                 2586      763    1266      557        4029         2506         44.9          0.0             0           6 (1)
```
```
margin+interval5                 1731      696     740      295        2262         2545         43.4          0.0             0           6 (2)
```
```
margin+interval5+insert          1716      326     995      395        3525         2470         38.0          0.0             0           9 (1)
```

`solutions` counts the window problems solved over the campaigns run here.  Of those, `insert` gave a date to a task that had none; `reopt` moved a date the plan already held; `nothing` did neither.  `plan moves` counts the moves of a planned date, the thing a maintenance service feels; the last column is the longest, and in brackets the median, wait of a task once the window had reached it.
