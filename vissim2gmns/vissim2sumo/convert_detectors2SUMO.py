#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Eclipse SUMO, Simulation of Urban MObility; see https://eclipse.dev/sumo
# Copyright (C) 2009-2026 German Aerospace Center (DLR) and others.
# This program and the accompanying materials are made available under the
# terms of the Eclipse Public License 2.0 which is available at
# https://www.eclipse.org/legal/epl-2.0/
# This Source Code may also be made available under the following Secondary
# Licenses when the conditions for such availability set forth in the Eclipse
# Public License 2.0 are satisfied: GNU General Public License, version 2
# or later which is available at
# https://www.gnu.org/licenses/old-licenses/gpl-2.0-standalone.html
# SPDX-License-Identifier: EPL-2.0 OR GPL-2.0-or-later

# @file    convert_detectors2SUMO.py
# @author  Lukas Grohmann <Lukas.Grohmann@ait.ac.at>
# @date    Aug 14 2015

"""
Parses induction loops and travel time measurements from a VISSIM .inpx file
and writes converted information to a given .add.xml file.
see documentation
"""
from __future__ import absolute_import
from __future__ import print_function

import json
import os
import sys
from xml.dom import minidom
from xml.dom.minidom import Document

import numpy as np
if 'SUMO_HOME' in os.environ:
    sys.path.append(os.path.join(os.environ['SUMO_HOME'], 'tools'))
import sumolib  # noqa


def dict_from_node_attributes(node):
    """takes a xml node and returns a dictionary with its attributes"""
    return dict((attn, node.getAttribute(attn)) for attn in
                node.attributes.keys())


def nparr_from_dict_list(dicl_tab, col_ns, col_ts):
    """converts a dictionary into an np array table structure"""
    return np.array([tuple(rd.get(cn, '-1') for cn in col_ns) for rd in
                     dicl_tab], dtype=np.dtype(list(zip(col_ns, col_ts))))


def get_induction_loops(inpx_doc):
    induction_tab = [dict_from_node_attributes(nd) for nd in
                     inpx_doc.getElementsByTagName('dataCollectionPoint')]
    return induction_tab


def get_travel_time_detectors(inpx_doc):
    travel_time_tab = []
    for detector in \
            inpx_doc.getElementsByTagName('vehicleTravelTimeMeasurement'):
        travel_time_d = dict_from_node_attributes(detector)
        start = detector.getElementsByTagName('start')[0]
        travel_time_d['startLink'] = start.getAttribute('link')
        travel_time_d['startPos'] = start.getAttribute('pos')
        end = detector.getElementsByTagName('end')[0]
        travel_time_d['endLink'] = end.getAttribute('link')
        travel_time_d['endPos'] = end.getAttribute('pos')
        travel_time_tab.append(travel_time_d)
    return travel_time_tab


def get_detector_coords_from_link(link_id, link_tab, pathlen):
    link = [li for li in link_tab if li["no"] == link_id]
    if len(link) > 0:
        points = link[0]["points"]
        return get_point_on_polyline(points, float(pathlen))
    else:
        print("link not found")


def convert_vissim_to_sumo_coords(vissim_point, net_offset):
    sumo_loop_coords = [vissim_point[0] + float(net_offset[0]),
                        vissim_point[1] + float(net_offset[1])]
    return sumo_loop_coords


def map_vissim_lanes(link_id, position, link_tab, edges, net_offset, lane_index=None):
    """Find the lane positions on the closest SUMO segment of a Vissim link."""
    vissim_point = get_detector_coords_from_link(link_id, link_tab, position)
    if vissim_point is None:
        return []
    point = convert_vissim_to_sumo_coords(vissim_point, net_offset)
    closest_lanes = []
    closest_distance = float('inf')
    for edge in edges:
        edge_lanes = []
        edge_distance = float('inf')
        for lane in edge['lanes']:
            if lane_index is not None and lane['index'] != lane_index:
                continue
            shape = [tuple(map(float, coord.split(',')[:2])) for coord in lane['shape'].split()]
            if len(shape) < 2:
                continue
            offset, distance = sumolib.geomhelper.polygonOffsetAndDistanceToPoint(point, shape)
            edge_lanes.append((lane['id'], min(offset, float(lane['length']))))
            edge_distance = min(edge_distance, distance)
        if edge_distance < closest_distance:
            closest_lanes, closest_distance = edge_lanes, edge_distance
    return closest_lanes


def create_measurement_file(induction_tab, travel_time_tab,
                            edge_tab, link_tab, net_offset, reference_positions=None):
    result_doc = Document()
    root = result_doc.createElement("additional")
    result_doc.appendChild(root)
    edges_by_link = {}
    for edge in edge_tab:
        edges_by_link.setdefault(edge['id'].split('[', 1)[0], []).append(edge)

    for loop in induction_tab:
        link_id, lane_number = loop['lane'].split()
        if reference_positions is not None:
            lanes = reference_positions["induction"].get(loop["no"], [])
        else:
            lanes = map_vissim_lanes(
                link_id, loop['pos'], link_tab, edges_by_link.get(link_id, ()), net_offset,
                lane_index=str(int(lane_number) - 1),
            )
        if not lanes:
            print(f"Warning: Skipping unmapped induction loop {loop['no']} on link {link_id}.", file=sys.stderr)
            continue
        lane_id, offset = lanes[0]
        ind_loop = result_doc.createElement("inductionLoop")
        ind_loop.setAttribute("id", "_".join([loop["no"], loop["name"]]))
        ind_loop.setAttribute("lane", lane_id)
        ind_loop.setAttribute("pos", str(offset))
        ind_loop.setAttribute("file", "ind_out.xml")
        ind_loop.setAttribute("period", "900")
        root.appendChild(ind_loop)

    for det in travel_time_tab:
        if reference_positions is not None:
            entry_lanes, exit_lanes = reference_positions["travel_times"].get(det["no"], ([], []))
        else:
            entry_link, exit_link = det['startLink'], det['endLink']
            entry_lanes = map_vissim_lanes(
                entry_link, det['startPos'], link_tab, edges_by_link.get(entry_link, ()), net_offset
            )
            exit_lanes = map_vissim_lanes(
                exit_link, det['endPos'], link_tab, edges_by_link.get(exit_link, ()), net_offset
            )
        if not entry_lanes or not exit_lanes:
            print(f"Warning: Skipping unmapped travel-time measurement {det['no']}.", file=sys.stderr)
            continue

        travel_time = result_doc.createElement("entryExitDetector")
        travel_time.setAttribute("id", det["no"])
        travel_time.setAttribute("period", "900")
        travel_time.setAttribute("file", "time_out.xml")
        for tag, lanes in (('detEntry', entry_lanes), ('detExit', exit_lanes)):
            for lane_id, offset in lanes:
                point = result_doc.createElement(tag)
                point.setAttribute("lane", lane_id)
                point.setAttribute("pos", str(offset))
                travel_time.appendChild(point)
        root.appendChild(travel_time)
    return result_doc


def get_point_on_polyline(points, pathlen):
    if len(points) < 2:
        return None
    points = np.array(points, dtype=float)
    index, rem_len = get_segment_of_polyline(points, pathlen)
    # check if index is reasonable value
    if index <= 0:
        print("WARNING: got invalid point on polyline")
        return None
    if index == len(points):
        return points[-1]
    P = np.array(points[index - 1])
    # if the remaining length is within tolerance, snap to initial point
    if rem_len <= 1.0e-3:
        return P
    Q = np.array(points[index])
    PQ = Q - P  # Vektor PQ
    vn = PQ / np.linalg.norm(PQ)                # normierter Richtungsvektor
    return P + vn * rem_len


def get_segment_of_polyline(points, pathlen):
    """take a polyline and return the segment index where pathlen along the polyline lies
    """
    # check if pathlen is < 0
    if pathlen < 0:
        return 0, None
    seg_lens = get_segment_lengths(points)
    # check if pathlen is longer than polyline
    #   with a tolerance of 1e-4
    if pathlen > sum(seg_lens) + 1e-3:
        return -1, pathlen - sum(seg_lens)
    lm_segG = np.r_[0., np.cumsum(seg_lens)]
    index = np.digitize([pathlen], lm_segG).item()
    return (index, pathlen - lm_segG[index - 1])


def get_segment_lengths(points):
    dxyz = np.diff(points, axis=0)
    return np.linalg.norm(dxyz, axis=1)


def get_vissim_data(inpxdoc):
    link_tab = []
    for link in inpxdoc.getElementsByTagName('link'):
        link_d = {}
        link_d['no'] = link.getAttribute('no')
        link_d['lanes'] = []
        link_d['points'] = []
        for lane in link.getElementsByTagName('lane'):
            link_d['lanes'].append({'width': lane.getAttribute('width')})
        link_tab.append(link_d)
        points = link.getElementsByTagName('point3D') or link.getElementsByTagName('linkPolyPoint')
        for point in points:
            link_d['points'].append([point.getAttribute('x'),
                                     point.getAttribute('y')])

    from_to_tab = []
    for lin in inpxdoc.getElementsByTagName('link'):
        if lin.hasChildNodes():
            lep_d = {}      # link end point dict
            for ept in ('fromLinkEndPt', 'toLinkEndPt'):
                lep_nd = lin.getElementsByTagName(ept)
                ch0 = ept[0]    # identifier 'f'rom / 't'o
                if len(lep_nd) > 0:
                    dic = dict_from_node_attributes(lep_nd.item(0))
                    if 'link' not in dic:
                        dic['link'], dic['lane'] = dic['lane'].split()
                    lep_d.update(dict((ch0 + '_' + key, value)
                                      for key, value in dic.items()))
            lep_d.update({'_link': lin.getAttribute('no')})
            from_to_tab.append(lep_d)
    # which columns to pick ?
    from_to_tab = nparr_from_dict_list(
        from_to_tab,
        '_link f_link f_lane t_link t_lane'.split(),
        'O O i O i'.split())
    return link_tab, from_to_tab


def get_sumo_data(sumodoc):
    """parse the SUMO data"""
    junc_tab = []
    conn_tab = []
    edge_tab = []
    for edge in sumodoc.getElementsByTagName('edge'):
        edge_d = dict_from_node_attributes(edge)
        edge_d['lanes'] = []
        for lane in edge.getElementsByTagName('lane'):
            edge_d['lanes'].append(dict_from_node_attributes(lane))
        edge_tab.append(edge_d)
    junc_tab = [dict_from_node_attributes(nd) for
                nd in sumodoc.getElementsByTagName('junction')]
    col_n = ('id', 'type', 'x', 'y', 'incLanes', 'intLanes')
    col_t = ('O', ) * 6
    junc_tab = nparr_from_dict_list(junc_tab, col_n, col_t)
    conn_tab = [dict_from_node_attributes(nd) for
                nd in sumodoc.getElementsByTagName('connection')]
    col_n = ('from', 'to', 'fromLane', 'toLane', 'via')
    col_t = ('O', ) * 5
    conn_tab = nparr_from_dict_list(conn_tab, col_n, col_t)
    return junc_tab, conn_tab, edge_tab


def get_conn_verb_rel(conn_tab, from_to_tab):
    """returns 2 dictionaries, which contains the relation between connections
    and verbinder"""

    conn_link_d = {}  # key = verbinder.id, value = list<connection.id>
    link_conn_d = {}  # key = connection.id, value = verbinder.id
    for conn in conn_tab:
        #
        if ':' not in conn['from']:
            link = from_to_tab[
                (from_to_tab['f_link'] == conn['from'].split("[")[0]) & (
                    from_to_tab['t_link'] == conn['to'].split("[")[0])]
            if len(link) > 0:
                # dictionary to get the connection id for a given verbinder id
                link_conn_d[conn['via']] = link['_link'][0]
                if link["_link"][0] in conn_link_d:
                    conn_link_d[link["_link"][0]].append(conn['via'])
                else:
                    conn_link_d[link["_link"][0]] = [conn['via']]
            else:
                print("from: " + conn['from'] + "to: " + conn['to'])
    return link_conn_d, conn_link_d


# MAIN
if __name__ == '__main__':
    op = sumolib.options.ArgumentParser(description='detector conversion utility (VISSIM.inpx to SUMO)')
    op.add_argument('--vissim-input', '-V', category="input", required=True, type=op.file,
                    help='VISSIM inpx file path')
    op.add_argument('--output-file', '-o', category="output", required=True, type=op.file,
                    help='output file name')
    op.add_argument('--SUMO-net', '-S', category="input", required=True, type=op.net_file,
                    help='SUMO net file path')
    op.add_argument('--reference-map', type=op.file, help='optional detector positions for a SUMO reference')
    args = op.parse_args()
    print("\n", args, "\n")
    print('\n---\n\n* loading VISSIM net:\n\t', args.vissim_input)
    sumo_doc = minidom.parse(args.SUMO_net)
    inpx_doc = minidom.parse(args.vissim_input)
    net_offset = sumo_doc.getElementsByTagName('location')[0].getAttribute(
        'netOffset').split(',')
    link_tab, _ = get_vissim_data(inpx_doc)
    _, _, edge_tab = get_sumo_data(sumo_doc)
    induction_tab = get_induction_loops(inpx_doc)
    travel_time_tab = get_travel_time_detectors(inpx_doc)

    reference_positions = None
    if args.reference_map:
        with open(args.reference_map, encoding="utf-8") as mapping:
            reference_positions = json.load(mapping)
    result_doc = create_measurement_file(induction_tab,
                                         travel_time_tab,
                                         edge_tab,
                                         link_tab,
                                         net_offset, reference_positions)

    with open("%s.add.xml" % args.output_file, "w", encoding="utf-8") as ofh:
        result_doc.writexml(ofh, addindent='    ', newl='\n')
