import pandas as pd
from pathlib import Path

data = [
    ["12 Mitchell St, Darwin NT 0800", -12.4634, 130.8456],
    ["1 Bennett St, Darwin NT 0800", -12.4637, 130.8443],
    ["7 Esplanade, Darwin NT 0800", -12.4630, 130.8448],
    ["2 Cavenagh St, Darwin NT 0800", -12.4639, 130.8449],
    ["3 Smith St, Darwin NT 0800", -12.4636, 130.8452],
    ["15 Knuckey St, Darwin NT 0800", -12.4628, 130.8441],
    ["10 Daly St, Darwin NT 0800", None, None],
    ["25 Woods St, Darwin NT 0800", None, None],
    ["45 Mitchell St, Darwin NT 0800", None, None],
    ["80 Smith St, Darwin NT 0800", None, None],
    ["5 Lindsay St, Darwin NT 0800", None, None],
]

df = pd.DataFrame(data, columns=["address", "lat", "lon"])
Path("C:\\Microburbs\\Data").mkdir(exist_ok=True)
df.to_csv("C:\\Microburbs\\Data\\addresses.csv", index=False)
print("addresses.csv created successfully at C:\\Microburbs\\Data\\addresses.csv")
df.head()
