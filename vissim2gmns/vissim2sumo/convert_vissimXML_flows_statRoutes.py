#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Eclipse SUMO, Simulation of Urban MObility; see https://eclipse.dev/sumo
# Copyright (C) 2015-2026 German Aerospace Center (DLR) and others.
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License 2.0 which is available at
# https://www.eclipse.org/legal/epl-2.0/
# This Source Code may also be made available under the following Secondary
# Licenses when the conditions for such availability set forth in the Eclipse
# Public License 2.0 are satisfied: GNU General Public License, version 2
# or later which is available at
# https://www.gnu.org/licenses/old-licenses/gpl-2.0-standalone.html
# SPDX-License-Identifier: EPL-2.0 OR GPL-2.0-or-later

# @file    convert_vissimXML_flows_statRoutes.py
# @author  Lukas Grohmann <Lukas.Grohmann@ait.ac.at>
# @author  Gerald Richter <Gerald.Richter@ait.ac.at>
# @date    Jun 09 2015

"""
Parses flows and static routes from a VISSIM .inpx file
and writes converted information to a SUMO routes (.rou.xml) file.
(see source documentation)

example usage:
    python3 convert_vissimXML_flows_statRoutes.py my_VISSIM_scenario.inpx my_VISSIM_scenario.net.xml
    -o my_VISSIM_routes.rou.xml

see also:
    python3 convert_vissimXML_flows_statRoutes.py -h
"""
from __future__ import absolute_import
from __future__ import print_function

import json
import os
import sys
from itertools import groupby
from xml.dom import minidom
from xml.dom.minidom import Document
import numpy as np
if 'SUMO_HOME' in os.environ:
    sys.path.append(os.path.join(os.environ['SUMO_HOME'], 'tools'))
import sumolib  # noqa


def _dict_from_node_attributes(node):
    """takes xml node and returns a dict with its attributes
    """
    return dict((attn, node.getAttribute(attn)) for attn in
                node.attributes.keys())


# FUNKTIONEN
def parse_flows(xmldoc):
    """parses the vehicleInput flows from the VISSIM data
    :param xmldoc:  input VISSIM xml
    :type xmldoc:   xml.dom.minidom.Document
    :return:    flow data by VISSIM start link id
    :rtype:     dict

    .. note:: time frames are converted from [ms] -> [s]
    .. todo:: remove the redundant col2 in ['flow']
    """
    flw_d = dict()          # local flows dict
    for v_input in xmldoc.getElementsByTagName('vehicleInput'):
        v_input_d = _dict_from_node_attributes(v_input)
        v_input_d["vehComp"] = []
        v_input_d["volType"] = []
        v_input_d["flow"] = []
        for volume in v_input.getElementsByTagName('timeIntervalVehVolume'):
            v_input_d["vehComp"].append(volume.getAttribute('vehComp'))
            v_input_d["volType"].append(volume.getAttribute('volType'))
            # keeping (timeInterval, volume, vehicle composition)
            #   time interval converted to [s]
            v_input_d["flow"].append(
                [float(volume.getAttribute('timeInt').split(" ")[1]) / 1000,
                 float(volume.getAttribute('volume')),
                 float(volume.getAttribute('vehComp'))])        # FIXME: nasty, redundant
        if not v_input_d["flow"]:
            continue
        v_input_d["flow"] = np.array(v_input_d["flow"])
        # here goes a VISSIM linkId as key (& value)
        if v_input_d["link"] in flw_d:
            print(
                f"Warning: Multiple vehicle inputs share Vissim link {v_input_d['link']}. "
                "The last input defines the exported flow on that link.",
                file=sys.stderr,
            )
        flw_d[v_input_d["link"]] = v_input_d
    return flw_d


def parse_max_acc(xmldoc):
    """parses the vehicle acceleration distributions from the VISSIM data
    :param xmldoc:  input VISSIM xml
    :type xmldoc:   xml.dom.minidom.Document
    :return:    map of 1st acceleration function data point value by str(numeric id)
    :rtype:     dict
    """
    acc_d = dict()
    for max_acc in xmldoc.getElementsByTagName('maxAccelerationFunction'):
        acc_d[max_acc.getAttribute('no')] = max_acc.getElementsByTagName(
            'accelerationFunctionDataPoint')[0].getAttribute('y')
    return acc_d


def parse_speed_avg(xmldoc):
    """parses the vehicle speed distribution from the VISSIM data
    :param xmldoc:  input VISSIM xml
    :type xmldoc:   xml.dom.minidom.Document
    :return:    map of some speed averages by str(numeric id)
    :rtype:     dict

    .. note:: the average is only approximated
    """
    spd_d = dict()           # local speeds dict
    for tag in ("desSpeedDistribution", "speedDistribution"):
        for distribution in xmldoc.getElementsByTagName(tag):
            speeds = [
                float(point.getAttribute("x"))
                for point in distribution.getElementsByTagName("speedDistributionDataPoint")
            ]
            if speeds:
                spd_d[distribution.getAttribute("no")] = str(sum(speeds) / len(speeds) / 3.6)
    return spd_d


def parse_length(xmldoc):
    """parses the vehicle type lengths from the VISSIM data
    :param xmldoc:  input VISSIM xml
    :type xmldoc:   xml.dom.minidom.Document
    :return:    map of lengths by str(numeric type)
    :rtype:     dict
    """
    len_d = dict()
    model_d = dict()
    # get model data
    for model in xmldoc.getElementsByTagName('model2D3D'):
        model_d[model.getAttribute('no')] = model.getElementsByTagName(
            'model2D3DSegment')[0].getAttribute('length')
    # calculate length data
    for model_dist in xmldoc.getElementsByTagName('model2D3DDistribution'):
        elements = model_dist.getElementsByTagName(
            'model2D3DDistributionElement')
        length = 0
        total_probability = 0
        for element in elements:
            total_probability += float(element.getAttribute('share'))
        for element in elements:
            length += (
                float(element.getAttribute('share')) / total_probability) * \
                float(model_d[element.getAttribute('model2D3D')])
        len_d[model_dist.getAttribute('no')] = str(length)
    return len_d


def parse_veh_comp(xmldoc):
    """parses the vehicle composition from the VISSIM data
    :param xmldoc:  input VISSIM xml
    :type xmldoc:   xml.dom.minidom.Document
    :return:    relevant VISSIM vehicleComposition data
    :rtype:     dict of list of dict
    """
    veh_cmp_d = dict()          # local vehicle compositions' dict
    for vehicle_comp in xmldoc.getElementsByTagName('vehicleComposition'):
        rel_flows = vehicle_comp.getElementsByTagName(
            'vehicleCompositionRelativeFlow')
        flow_l = []
        for flow in rel_flows:
            flw_d = {
                'desSpeedDistr': flow.getAttribute('desSpeedDistr'),
                'rel_flow': flow.getAttribute('relFlow'),
                'vehType': flow.getAttribute('vehType'),
            }
            flow_l.append(flw_d)
        # list of dictionaries
        veh_cmp_d[vehicle_comp.getAttribute('no')] = flow_l
    return veh_cmp_d


def parse_vehicle_types(xmldoc, acc_d, length_d):
    """parses the vehicle types from the VISSIM data
    :param xmldoc:  input VISSIM xml
    :type xmldoc:   xml.dom.minidom.Document
    :return:    relevant VISSIM vehicle type data
    :rtype:     dict of dict
    """
    veh_type_d = dict()
    for veh_type in xmldoc.getElementsByTagName('vehicleType'):
        type_d = {
            'id':       veh_type.getAttribute('no'),
            'length':   length_d[veh_type.getAttribute('model2D3DDistr')],
            'acc':      acc_d[veh_type.getAttribute('maxAccelFunc')],
        }
        veh_type_d[veh_type.getAttribute('no')] = type_d
    return veh_type_d


def get_connector_links(xmldoc):
    """Map each Vissim connector ID to its approach and receiving links."""
    connector_links = {}
    for link in xmldoc.getElementsByTagName("link"):
        start = link.getElementsByTagName("fromLinkEndPt")
        end = link.getElementsByTagName("toLinkEndPt")
        if start and end:
            connector_links[link.getAttribute("no")] = (
                start[0].getAttribute("link") or start[0].getAttribute("lane").split()[0],
                end[0].getAttribute("link") or end[0].getAttribute("lane").split()[0],
            )
    return connector_links


def _map_route_links(
    vissim_links: list[str],
    edges_by_link: dict[str, list[str]],
    incoming_edges: dict[str, list[str]],
    first_edge: str | None = None,
    last_edge: str | None = None,
) -> list[str]:
    """Find a connected SUMO route through the specified Vissim links."""
    if not vissim_links:
        return []
    previous_paths = {}
    for index, link_id in enumerate(vissim_links):
        segments = edges_by_link.get(link_id)
        if not segments:
            return []
        # Vehicle inputs normally enter at the start of their Vissim link.
        initial_edge = first_edge or segments[0]
        current_paths = {initial_edge: [initial_edge]} if index == 0 else {}
        for edge in segments:
            if edge in current_paths:
                continue
            for incoming in incoming_edges.get(edge, ()):
                path = current_paths.get(incoming) or previous_paths.get(incoming)
                if path:
                    current_paths[edge] = [*path, edge]
                    break
        if not current_paths:
            return []
        previous_paths = current_paths
    return previous_paths.get(last_edge or segments[-1], [])


def _edge_segments(edge_ids):
    edges_by_link = {}
    for edge in edge_ids:
        edges_by_link.setdefault(edge.split("[", 1)[0], []).append(edge)
    for segments in edges_by_link.values():
        segments.sort(key=lambda edge: tuple(int(part[:-1]) for part in edge.split("[")[1:]))
    return edges_by_link


def _unambiguous_input_routes(xmldoc, inputs, edge_ids, incoming_edges, connector_links):
    """Follow a unique default continuation when the INPX has no route decisions."""
    if any(
        element.tagName.startswith("vehicleRoutingDecision") and element.hasAttribute("no")
        for element in xmldoc.getElementsByTagName("*")
    ):
        return {}

    edges_by_link = _edge_segments(edge_ids)
    choices = {}
    for link in xmldoc.getElementsByTagName("link"):
        connector = link.getAttribute("no")
        if connector in connector_links and link.getAttribute("direction") in ("", "ALL"):
            origin, destination = connector_links[connector]
            choices.setdefault(origin, []).append((connector, destination))
    routes = {}
    for origin in inputs:
        path = [origin]
        seen = {origin}
        current = origin
        while len(choices.get(current, ())) == 1:
            connector, following = choices[current][0]
            if following in seen:
                break
            if connector in edges_by_link:
                path.append(connector)
            path.append(following)
            seen.add(following)
            current = following
        if choices.get(current):
            continue
        sumo_path = _map_route_links(path, edges_by_link, incoming_edges)
        if sumo_path:
            routes[origin] = [{
                "r_id": "default",
                "definition_id": f"vissim_input_{origin}",
                "decision_id": "",
                "links": sumo_path,
                "rel_flow": np.empty((0, 2)),
                "starts_on_connector": False,
            }]
    return routes


def parse_routes(
    xmldoc, edge_id_list, connector_links, incoming_edges, edge_positions, reference_routes=None
):
    """parses the VISSIM route information of statically defined routes ONLY
    :param xmldoc:  input VISSIM xml
    :type xmldoc:   xml.dom.minidom.Document
    :param edge_id_list:    the name says it all; SUMO edge ids
    :param connector_links: Vissim approach and receiving links by connector ID
    :param incoming_edges: SUMO predecessors by edge id
    :param edge_positions: Source start and end stations of rebuilt SUMO edges
    :return:    routes by VISSIM start link id, with respective destination routes
    :rtype:     dict

    .. note:: time frames are converted from [ms] -> [s]
    .. todo:: extend for non-static routes
    """
    edges_by_link = _edge_segments(edge_id_list)
    rts_by_start_d = dict()     # dictionary[start_link] = list(<Route>)
    # loop over all routing decisions
    for decision in xmldoc.getElementsByTagName('vehicleRoutingDecisionStatic'):
        start_link = decision.getAttribute('link')
        start_routes = rts_by_start_d.setdefault(start_link, [])
        decision_id = decision.getAttribute("no")
        for vehRtStatic in decision.getElementsByTagName('vehicleRouteStatic'):
            dest_link = vehRtStatic.getAttribute("destLink")
            route_id = vehRtStatic.getAttribute("no")
            route_d = {
                "start_link": start_link,
                "dest_link": dest_link,
                "r_id": route_id,
                "decision_id": decision_id,
                "definition_id": f"vissim_{decision_id}_{route_id}",
                "rel_flow": [],
            }
            # split into separate time intervals' relative flow data
            for tIrFlow in map(str.strip, str(vehRtStatic.getAttribute('relFlow')).split(',')):
                if len(tIrFlow) == 0:
                    continue
                temp = tIrFlow.split()      # get "id", "tInterval:relFlow"
                try:
                    tIrFlow = map(float, temp[1].split(':'))    # grab [tInterval, relFlow]
                except TypeError:
                    print('- WARNING - incomplete relative flow definition in inpx\n',
                          decision.toxml())
                route_d["rel_flow"].append(list(tIrFlow))
            tIrFlow = np.array(route_d["rel_flow"])
            if len(tIrFlow) > 0:
                tIrFlow[:, 0] /= 1000            # VISSIM time intervals [ms]->[s]
                route_d["rel_flow"] = tIrFlow
            else:
                # create something.. 0 rows, 2 cols
                # NOTE: better None, but takes some adaption work
                route_d["rel_flow"] = np.empty((0, 2), dtype="f")

            source_links = [
                start_link,
                *(ref.getAttribute("key") for ref in vehRtStatic.getElementsByTagName("intObjectRef")),
                dest_link,
            ]
            source_links = [link for link, _ in groupby(source_links)]
            route_links = []
            for index, link in enumerate(source_links):
                # Plain rebuilt networks keep each connector as a routable
                # edge. Native networks represent connectors as lane movements.
                if link in edges_by_link or link not in connector_links:
                    route_links.append(link)
                elif index in (0, len(source_links) - 1):
                    route_links.extend(connector_links[link])
            route_links = [link for link, _ in groupby(route_links)]

            first_edge = last_edge = None
            start_pos = decision.getAttribute("pos")
            start_segments = edges_by_link.get(start_link, [])
            if (
                start_link in connector_links and start_pos and start_segments
                and start_segments[0] in edge_positions
            ):
                station = float(start_pos)
                first_edge = min(
                    start_segments,
                    key=lambda edge: abs(edge_positions[edge][0] - station),
                )
            dest_pos = vehRtStatic.getAttribute("destPos")
            dest_segments = edges_by_link.get(dest_link, [])
            if dest_pos and dest_segments and dest_segments[0] in edge_positions:
                station = float(dest_pos)
                last_edge = min(
                    dest_segments,
                    key=lambda edge: abs(edge_positions[edge][1] - station),
                )
            if reference_routes is not None:
                sumo_links = reference_routes.get(route_d["definition_id"], [])
            else:
                sumo_links = _map_route_links(
                    route_links, edges_by_link, incoming_edges, first_edge, last_edge
                )
            if not sumo_links:
                reason = (
                    "Its source path could not be matched to the SUMO reference."
                    if reference_routes is not None
                    else "Its links are disconnected in the SUMO network."
                )
                print(
                    f"Warning: Skipping Vissim route {route_d['r_id']} from link {start_link} "
                    f"to {route_d['dest_link']}. {reason}",
                    file=sys.stderr,
                )
            # update with sumo ids info
            route_d["links"] = sumo_links
            route_d["starts_on_connector"] = first_edge is not None

            # add route object to dictionary
            start_routes.append(route_d)
    return rts_by_start_d


def calc_route_probability(routes_by_start_d, flow_d):
    """computes the route probabilities
    :param routes_by_start_d:   map by start link id with route dicts as values
    :type routes_by_start_d:    dict
    :param flow_d:      vissim vehicle in-flow data
    :type flow_d:       dict
    """
    for start_link, sl_routes in routes_by_start_d.items():
        if not sl_routes:
            continue
        if start_link not in flow_d:
            # we got no in-flow data for that route's start link
            print('- skipping probability calc tfor route without flow def. for VISSIM start link id:', start_link)
            continue
        # set 0 vectors for all time frames
        absolute_flow = flow_d[start_link]["flow"][:, 1]
        veh_comp = flow_d[start_link]["vehComp"]
        # time frames must have the same limits as flows, as checked before
        #   therefor all route flows for 1 start link must also have same limits
        # get all the startlink-route rel.flows-by-time-window lined up
        sl_rt_relF = np.stack([rt['rel_flow'] for rt in sl_routes])
        # all summed rel.flows by timeframe
        # sl_sum_relF =  sl_rt_relF.sum(axis=0)[:, 1:]         # keep shape (n x timeframes)
        sl_sum_relF = sl_rt_relF.sum(axis=0)[:, 1]          # shape (timeframes, )
        for route in routes_by_start_d[start_link]:
            # set the vehicle type for each route
            route["type"] = veh_comp
            route["probability"] = np.zeros_like(absolute_flow)
            # get a selector for all summed up flows > 0 (= relevant)
            comp_flow_sel = sl_sum_relF > 0.
            route["probability"][comp_flow_sel] = \
                (route["rel_flow"][comp_flow_sel, 1] / sl_sum_relF[comp_flow_sel])


def validate_rel_flow(routes_by_start_d, flow_d):
    """checks if a relative flow is missing and completes it if necessary
    essentially fixing a VISSIM inp -> inpx conversion bug
    :param routes_by_start_d:   map by start link id with route dicts as values
    :type routes_by_start_d:    dict
    :param flow_d:      vissim vehicle in-flow data
    :type flow_d:       dict

    .. note:: *modifies* routes_by_start_d
    """
    # VISSIM BUG!!: Relative Zuflüsse mit dem Wert 1.0 gehen bei der
    # Konversion von .inp zu .inpx verloren

    # compare all rel_flows with the reference flow
    # get all time frame limits from all routes
    # np.concatenate([rt['rel_flow'] for rtl in routes_by_start_d.values() for rt in rtl])
    for start_link, sl_routes in routes_by_start_d.items():
        if start_link not in flow_d:
            # should we remove the routes entry ?
            print('- skipping flow validation for route without flow def. for VISSIM start link id:', start_link)
            # CHECK: is this ok with later steps ?
            continue
        # grab all the time window starts from the flows
        #   NOTE: need slice here due to redundant veh_comp col.
        ref_time_shape = flow_d[start_link]["flow"][:, :2].copy()
        ref_time_shape[:, 1] = 1.        # set to default (VISSIM inp-> inpx BUG)
        for route in sl_routes:
            # check if there is a relative flow def. at all
            if len(route["rel_flow"]) == 0:
                # if not, append default
                route["rel_flow"] = ref_time_shape.copy()
                continue
            else:
                if not np.array_equal(ref_time_shape[:, 0], route["rel_flow"][:, 0]):
                    orig = dict(route["rel_flow"])
                    flow = ref_time_shape.copy()
                    for i, (time, _) in enumerate(flow):
                        flow[i][1] = orig.get(time, 0)
                    route["rel_flow"] = flow
        # copy back modifications
        routes_by_start_d[start_link] = sl_routes


def create_vTypeDistribution_elems(veh_comp_d, veh_type_d, speed_d, root):
    """append the vehicle distribution data to the given dom document
    :param veh_comp_d:
    :type veh_comp_d:   dict
    :param veh_type_d:
    :type veh_type_d:   dict
    :param speed_d:
    :type speed_d:      dict
    :param root:   XML root element to append children to

    .. note:: *modifies/extends* XML root element
    """
    # iterate vehicle compositions
    for c_id, comps in veh_comp_d.items():
        v_type_dist = root.ownerDocument.createElement("vTypeDistribution")
        v_type_dist.setAttribute("id", c_id)
        root.appendChild(v_type_dist)
        for comp in comps:
            v_type = root.ownerDocument.createElement("vType")
            v_type.setAttribute(
                "id",
                "t{}_D{}".format(
                    veh_type_d[comp["vehType"]]["id"],
                    c_id))
            v_type.setAttribute("accel", veh_type_d[comp["vehType"]]["acc"])
            v_type.setAttribute("length",
                                veh_type_d[comp["vehType"]]["length"])
            v_type.setAttribute("probability", comp["rel_flow"])
            v_type.setAttribute("maxSpeed", speed_d[comp["desSpeedDistr"]])
            v_type_dist.appendChild(v_type)
    # return route_doc


def create_routeDistribution_elems(routes_by_start_d, flow_d, root):
    """append the route distribution data into the given dom document
    :param routes_by_start_d:   map by start link id with route dicts as values
    :type routes_by_start_d:    dict
    :param root:   XML root element to append children to

    .. note:: *modifies/extends* XML root element
    """
    # iterating by VISSIM link id
    converted_shares = {}
    for start_link in routes_by_start_d:
        if start_link not in flow_d:
            # no flow, no go
            print('- skipping route dist. gen for route without flow def. for VISSIM start link id:', start_link)
            continue
        if len(routes_by_start_d[start_link]) == 0:
            continue
        ref_time = flow_d[start_link]["flow"][:, 0]
        for ic, time in enumerate(ref_time):
            weighted_routes = [
                (route, abs(float(route["probability"][ic])))
                for route in routes_by_start_d[start_link]
                if route["links"] and route["probability"][ic] != 0
            ]
            converted_share = sum(weight for _, weight in weighted_routes)
            if not converted_share:
                continue
            route_dist = root.ownerDocument.createElement("routeDistribution")
            # just a name
            distID = "_".join([start_link, str(time)])
            route_dist.setAttribute("id", distID)
            for route, weight in weighted_routes:
                route_node = root.ownerDocument.createElement("route")
                route_node.setAttribute("id", route["r_id"])
                route_node.setAttribute("edges", " ".join(route["links"]))
                route_node.setAttribute("probability", str(weight / converted_share))
                route_dist.appendChild(route_node)
            root.appendChild(route_dist)
            converted_shares[distID] = converted_share
    return converted_shares


def create_flow_elems(routes_by_start_d, flow_d, converted_shares, root, sim_end):
    """append the flow data to the given dom document
    :param routes_by_start_d:   map by start link id with route dicts as values
    :type routes_by_start_d:    dict
    :param flow_d:      vissim vehicle in-flow data
    :type flow_d:       dict
    :param root:   XML root element to append children to

    .. note:: *modifies/extends* XML root element
    """
    dom_flow_l = []
    for start_link in routes_by_start_d:
        if start_link not in flow_d:
            # we got no in-flow data for that route's start link
            print('- skipping flow gen for route without flow def. for VISSIM start link id:', start_link)
            continue
        if len(routes_by_start_d[start_link]) == 0:
            print('- found no routes by start link:', start_link)
            continue
        flows = flow_d[start_link]["flow"]
        # iterate over all the time frame starts from the flows
        ref_time = flows[:, 0]
        for index, (time, volume, vehicle_type) in enumerate(flows):
            distID = "_".join([start_link, str(time)])
            if volume > 0 and time < sim_end and distID in converted_shares:
                flow = root.ownerDocument.createElement("flow")
                flow.setAttribute("id", "fl{}_st{}".format(start_link,
                                                           time))
                flow.setAttribute("color", "1,1,0")
                flow.setAttribute("begin", str(time))
                next_time = ref_time[index + 1] if index < len(ref_time) - 1 else sim_end
                flow.setAttribute("end", str(min(next_time, sim_end)))
                flow.setAttribute("vehsPerHour", str(volume * converted_shares[distID]))
                flow.setAttribute("type", str(int(vehicle_type)))
                flow.setAttribute('route', distID)
                if routes_by_start_d[start_link][0]["starts_on_connector"]:
                    flow.setAttribute("departPos", "0")
                dom_flow_l.append(flow)
    dom_flow_l = sorted(dom_flow_l,
                        key=lambda dom: float(dom.getAttribute("begin")))
    for dom_obj in dom_flow_l:
        root.appendChild(dom_obj)
    # return route_doc


# MAIN
if __name__ == '__main__':
    op = sumolib.options.ArgumentParser(
        description='road network conversion utility for static route flows'
        ' (VISSIM.inpx to SUMO); generates SUMO routes definition file from'
        ' given inpx and derived (by netconvert) SUMO net.')
    op.add_argument('--output-file', '-o', default='routes.rou.xml', category="output", type=op.route_file,
                    help='output file name (default: %(default)s)')
    op.add_argument('--vissim-file', '-V', dest="vissim_file", category="input", required=True, type=op.file,
                    help='VISSIM inpx file path')
    op.add_argument('--sumo-net-file', '-n', dest="sumo_net_file", category="input", required=True, type=op.net_file,
                    help='SUMO net file path')
    op.add_argument('--reference-map', type=op.file, help='optional matched static routes for a SUMO reference')
    args = op.parse_args()
    # print("\n", args, "\n")

    #
    # Input data ##########
    #
    print('\n---\n\n* loading VISSIM net:\n\t', args.vissim_file)
    inpx_doc = minidom.parse(args.vissim_file)
    print('\n---\n\n* loading SUMO net:\n\t', args.sumo_net_file,)
    sumo_doc = minidom.parse(args.sumo_net_file)

    print('+ building edge list...')
    # Rebuilt edges carry their source stations in metres.
    sumo_edge_ids = []
    edge_positions = {}
    for edge in sumo_doc.getElementsByTagName("edge"):
        if edge.hasAttribute("function"):
            continue
        edge_id = edge.getAttribute("id")
        sumo_edge_ids.append(edge_id)
        params = {
            param.getAttribute("key"): param.getAttribute("value")
            for param in edge.getElementsByTagName("param")
        }
        if "vissim.startPos" in params and "vissim.endPos" in params:
            edge_positions[edge_id] = (
                float(params["vissim.startPos"]), float(params["vissim.endPos"])
            )
    incoming_edges = {}
    for connection in sumo_doc.getElementsByTagName('connection'):
        incoming_edges.setdefault(connection.getAttribute('to'), []).append(
            connection.getAttribute('from')
        )
    print('\tOK.')

    print('+ building "Verbinder"("connector") info...')
    # to check if a link is a verbinder
    connector_links = get_connector_links(inpx_doc)
    print('\tOK.')

    print('\n---')
    #
    # Vehicle Speeds, distributions, types ##########
    #
    print('* parsing speeds...')
    # parse vehicle type data
    speed_d = parse_speed_avg(inpx_doc)
    print('* parsing vehicle distributions...')
    # get the vehicle distribution
    vehicle_comp_d = parse_veh_comp(inpx_doc)
    print('* parsing vehicle types...')
    # parse vehTypes and combine the information with acceleration and length data
    vehicle_type_d = parse_vehicle_types(inpx_doc, parse_max_acc(inpx_doc),
                                         parse_length(inpx_doc))
    print('OK.\n---')

    #
    # Flows and Routes ##########
    #
    # TODO: maybe make flows and routes conversion switchable by option ?
    print('* parsing vehicle in-flow definitions...')
    # parse flows
    flow_d = parse_flows(inpx_doc)
    print('* parsing vehicle routes...')
    reference_routes = None
    if args.reference_map:
        with open(args.reference_map, encoding="utf-8") as mapping:
            reference_routes = json.load(mapping)["routes"]
    routes_by_start_d = parse_routes(
        inpx_doc, sumo_edge_ids, connector_links, incoming_edges, edge_positions, reference_routes
    )
    if not routes_by_start_d and flow_d and reference_routes is None:
        routes_by_start_d = _unambiguous_input_routes(
            inpx_doc, flow_d, sumo_edge_ids, incoming_edges, connector_links
        )
    # Keep all route definitions. Use the existing direct input assignment for
    # demand when several routing decisions share an input link.
    flow_routes = {
        start: [route for route in routes if route["decision_id"] == routes[-1]["decision_id"]]
        for start, routes in routes_by_start_d.items()
        if start in flow_d and routes
    }
    missing_inputs = [
        start for start, entry in flow_d.items()
        if np.any(entry["flow"][:, 1] > 0)
        and not any(route["links"] for route in flow_routes.get(start, ()))
    ]
    if missing_inputs:
        print(
            "Warning: No connected static or unambiguous default route for Vissim input links "
            + ", ".join(missing_inputs) + ". Their vehicle flows were omitted.",
            file=sys.stderr,
        )
    print('+ validating relative flows...')
    # validate relative flows
    validate_rel_flow(flow_routes, flow_d)
    print('+ setting route branching probabilities...')
    # computes the probability for each route
    calc_route_probability(flow_routes, flow_d)
    print('OK.\n---')

    #
    # XML generation ##########
    #
    print('* output routes generation...')
    # create dom document and define routes + flows
    result_doc = Document()
    routes_Elem = result_doc.createElement("routes")
    result_doc.appendChild(routes_Elem)

    create_vTypeDistribution_elems(vehicle_comp_d, vehicle_type_d, speed_d, routes_Elem)
    if edge_positions or reference_routes is not None:
        for routes in routes_by_start_d.values():
            for route in routes:
                if route["links"]:
                    definition = result_doc.createElement("route")
                    definition.setAttribute("id", route["definition_id"])
                    definition.setAttribute("edges", " ".join(route["links"]))
                    routes_Elem.appendChild(definition)
    print('-' * 3)
    converted_shares = create_routeDistribution_elems(flow_routes, flow_d, routes_Elem)
    print('-' * 3)
    if flow_routes:
        sim_end = float(inpx_doc.getElementsByTagName("simulation")[0].getAttribute("simPeriod"))
        create_flow_elems(flow_routes, flow_d, converted_shares, routes_Elem, sim_end)
    print('OK.\n---')

    print('* writing output:')
    # write the data into a .rou.xml file
    out_Fn = args.output_file
    if not out_Fn.endswith('.xml'):
        out_Fn += '.xml'
    with open(out_Fn, "w", encoding="utf-8") as ofh:
        result_doc.writexml(ofh, addindent='    ', newl='\n')
    print('. data written to:\n\t', out_Fn)
