##############################################################
# Created Date: Wednesday, December 2nd 2026
# Contact Info: luoxiangyong01@gmail.com
# Author/Copyright: Mr. Xiangyong Luo
##############################################################

from pathlib import Path

def vissim_to_sumo(self, vissim_network: str | Path, **kwargs) -> str:
    """This is a sub-function that convert vissim inpx file to sumo for micro-simulation

    Args:
        vissim_network (str | Path): The path to the vissim inpx file
        **kwargs: Additional keyword arguments for the conversion process
            -- output_dir: if specified, generated sumo files will save to it, if not, will save to the same folder as vissim_network

    Returns:
        str: The path to the generated sumo network files
    """

    # The general steps are:
    # 1. check if sumo installed in the user's operation system, if not, stop and tell user to install sumo first
    # 2. Use netconvert to convert vissim inpx file to sumo .net.xml file
    # 3. use convert_vissimSML_flows_statRoutes.py to Converting routes and vehicle flows
    # 4. use tls_vissimSML2SUMO.py to Converting traffic-light programs
    # 5. use convert_detectors2SUMO.py to Converting induction loops and travel-time measurements
