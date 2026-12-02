# vissim2gmns

vissim2gmns converts VISSIM files (.inpx, .fzp, .fhz) into GMNS format with WGS 1984 coordinates for easy GIS visualization and analysis.

Specifically:

> [!IMPORTANT]
>
> - convert **.inpx (Input XML)** to csv/geojson/shp files
> - convert **.fzp (Vehicle Records)** file to csv/geojson/shp files
> - convert **.fhz (Vehicle Inflow)** file to .csv file.

> [!TIP]
>
> - **.inpx file**
>
> this is the main Vissim network file that stores the `road geometry`, `signal controllers`, `vehicle inputs`, and `routing decisions`.
>
> - **.fzp file**
>
> this file logs detailed trajectory data for individual vehicles at every simulation time step. It captures metrics such as `coordinates`, `speed`, `acceleration`, `lane position`, and `link ID`.
>
> - **.fhz file**
>
> this evaluation file logs every event where a vehicle enters the simulation network. It records details like the `entry timestamp`, `vehicle type`, and `assigned input link`.

> [!Warning]
>
> We have deprecated the development of [vissim2geojson](https://pypi.org/project/vissim2geojson/) and the latest update have move to [vissim2gmns](https://github.com/xyluo25/vissim2gmns)

## Background Knowledge Before Use This Tool

1. **Vissim Simulation**

   This tool is to conver files geneated by PTV Vissim.

   You will get the layer file (.inpx):

   the .inpx can only open by PTV Vissim and you can use this tool to convert layer file to wgs1984 so that you can open  the layer using different platform (QGIS, Kepler.gl, ArcMap...)

   You will get simulation results (such as .fzp and .fhz, these files can open by PTV Vissim but not other platforms). You can use this tool to convert .fzp file to .geojson and .csv, .fhz file to .geojson and .csv, and then perform analysis based on the simulation results.

## How to use the tool

1. install from pypi

   `pip install vissim2gmns`
2. use case

   Sample user case at intersection
   ![1655249626589](https://github.com/xyluo25/vissim2gmns/blob/main/docs/image/README/1655249626589.png)

   ```python
   import  vissim2gmns as vg

   if__name__=="main":

       input_folder ="./datasets/one_intersection/"  # make sure your .inpx or fhz, fzp files are in your input_folder

       vissim = vg.VISSIM2GMNS(input_folder)

       # This will save output files inside your input_folder (geojson files will be generated in default)
       vissim.vissim_to_gmns()

       # You can decide which files to save: csv, geojson and shp

       isCsv = False  # defalut to False, you can change to True to save csv file
       isGeojsion = True  # default to True, you can change to False not to save the file
       isShp = False  # default to False, you can chagne to True to save  ESRI shp file
       vissim.vissim_to_gmns(isCsv=isCsv, isGeojson=isGeojson, isShp=isShp)

   ```

## Convert a Vissim network to SUMO

Install Eclipse SUMO and set `SUMO_HOME`, or add `netconvert` to `PATH` and make `sumolib` available to Python. [SUMO installation guide](https://eclipse.dev/sumo/docs/Installing/)

```python
from vissim2gmns.vissim2sumo import VISSIM2SUMO

converter = VISSIM2SUMO("model.inpx", output_dir="sumo_output")
network_file = converter.vissim_to_sumo()
```

The method returns the absolute path to `model.net.xml` and writes `model.rou.xml`, `model.add.xml`, and `model.sumocfg` beside it. Omit `output_dir` to write the files next to `model.inpx`. Commas in the output stem become underscores because SUMO reads commas as file-list separators. INPX files without links produce a diagnostic and return `None`. The default conversion also returns `None` with installation guidance when `netconvert` is unavailable.

If `netconvert` expects the older `link1` and `link2` conflict-area attributes, the converter retries using a temporary copy with the corresponding link names and right-of-way statuses. This allows SUMO 1.21.0 to import the Aveiro Port Vissim 2024 network.

For a single four-arm crossing with continuous single-lane links, the converter uses the Vissim stop lines, through lanes, and turn curves to build one SUMO junction. All movements on an approach start from the same lane endpoint. [SUMO connection geometry](https://eclipse.dev/sumo/docs/Networks/PlainXML.html#connection-descriptions)

When the INPX file has valid, distinct map and network reference points, the `.net.xml` includes a Mercator projection, a network offset, and WGS84 bounds in its `<location>` element. SUMO uses these fields to recover longitude and latitude from its metre-based network geometry. Missing, invalid, or identical reference points produce a local-coordinate network and a warning. [Vissim reference points](https://cgi.ptvgroup.com/vision-help/VISSIM_2026_EN-DE/en-us/Content/4_BasisdatenSim/Netzeinstellungen_Hinterg_karten.htm) · [SUMO geographic coordinates](https://eclipse.dev/sumo/docs/Geo-Coordinates.html)

The converter checks the imported network against the INPX road IDs and lane connections. It rebuilds the network from source geometry when the import loses a connection or a static route starts or ends on a connector. Vissim 2026 connector lane references are built directly, including lanes that begin or end on the connector. In a rebuilt network each connector has routable SUMO edges, and split edges have numbered suffixes such as `207[1]`. The converter reports any Vissim conflict areas that it cannot express as SUMO junction priorities. [SUMO Vissim import guide](https://eclipse.dev/sumo/docs/Networks/Import/Vissim.html) · [Vissim connector attributes](https://cgi.ptvgroup.com/vision-help/VISSIM_2026_EN-DE/en-us/Content/5_Netzbearbeiten/Strassennetz_Verb_str_Attr.htm)

The route file contains static routes and their vehicle flows. With no routing decisions, an input can also use a unique default path through the network. Rebuilt networks export mapped static routes as named definitions, including routes without a directly associated vehicle input. The converter reports unmapped routes and omits their share of input demand. Place referenced `.sig` files alongside the INPX file or at their relative paths to import fixed-time signals. Missing signal files are reported, and the other outputs are still written. The additional file contains mapped induction loops and travel-time measurements.

Pass an established SUMO network as `reference_network` to retain its geometry, connections, and signal programs. The converter checks geographic overlap and maps the INPX static routes and detector positions onto that network. Use a separate output directory to protect the reference file. [SUMO route trace matching](https://eclipse.dev/sumo/docs/Tools/Routes.html#tracemapperpy)

```python
converter = VISSIM2SUMO(
    "model.inpx",
    output_dir="sumo_output",
    reference_network="validated.net.xml",
)
network_file = converter.vissim_to_sumo()
```

Run the converted model with `sumo -c sumo_output/model.sumocfg`. The configuration uses paths relative to the `.sumocfg` file and ends the run at the Vissim simulation period. [SUMO configuration documentation](https://eclipse.dev/sumo/docs/Basics/Using_the_Command_Line_Applications.html#configuration-files)
