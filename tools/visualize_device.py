#
# BSD 3-Clause License
#
# Copyright (c) 2026, Christoph Neuhauser
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice, this
#    list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice,
#    this list of conditions and the following disclaimer in the documentation
#    and/or other materials provided with the distribution.
#
# 3. Neither the name of the copyright holder nor the names of its
#    contributors may be used to endorse or promote products derived from
#    this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
# DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
# FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
# SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
# OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
# OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
#

import argparse
import numpy as np
import matplotlib
import matplotlib.pyplot as plt
from memory_properties import MemoryProperty, convert_memory_property_flags_to_string


def filter_time(timestamps, values=None, start_timestamp=0.0, stop_timestamp=0.0, line=False):
    min_idx = np.searchsorted(timestamps, start_timestamp, side='left')
    max_idx = np.searchsorted(timestamps, stop_timestamp, side='right')
    if line:
        min_idx = max(min_idx - 1, 0)
        max_idx = max(min_idx + 1, len(timestamps))
    return timestamps[min_idx:max_idx], values[min_idx:max_idx] if values is not None else values


def filter_time_tuples(
        timestamp_value_tuples, values=None,
        start_timestamp=0.0, stop_timestamp=0.0, line=False):
    timestamps_min = np.array([start for (start, length) in timestamp_value_tuples])
    timestamps_max = np.array([start + length for (start, length) in timestamp_value_tuples])
    min_idx = np.searchsorted(timestamps_min, start_timestamp, side='left')
    max_idx = np.searchsorted(timestamps_max, stop_timestamp, side='right')
    if line:
        min_idx = max(min_idx - 1, 0)
        max_idx = max(min_idx + 1, len(timestamp_value_tuples))
    return timestamp_value_tuples[min_idx:max_idx], values[min_idx:max_idx] if values is not None else values


def main():
    #matplotlib.rcParams['pdf.fonttype'] = 42
    #matplotlib.rcParams['ps.fonttype'] = 42
    #matplotlib.rcParams.update({'font.family': 'Linux Biolinum O'})
    #matplotlib.rcParams.update({'font.size': 17.5})
    parser = argparse.ArgumentParser(
        prog='visualize.py', description='Visualizes the device timeline for a memstats.csv file.')
    parser.add_argument('filename')
    parser.add_argument('--frame-idx', type=int, default=-1)
    parser.add_argument('--plot-only-frame', action='store_true', default=False)
    parser.add_argument('--out', type=str, default=None)
    args = parser.parse_args()

    # General data
    file_format_version = 0

    # For frame subselection
    frame_idx_curr = 0
    frame_start_timestamp = -1
    frame_stop_timestamp = -1

    # GPU data (general)
    submit_timestamps = []
    image_acquire_timestamps = []
    DEVTYPE_INTEGRATED = 1
    DEVTYPE_DISCRETE = 2
    device_type = DEVTYPE_DISCRETE  # VkPhysicalDeviceType
    device_name = 'Unknown'

    event_ranges = []
    event_infos = []
    pipeline_dict = dict()
    command_to_pipeline_ptr_dict = dict()

    with open(args.filename, 'r') as f:
        for line in f:
            entries = line.strip().split(',')
            if len(entries) < 2:
                continue
            timestamp = float(entries[1]) * 1e-9
            if entries[0] == 'version':
                file_format_version = int(entries[2])
            elif entries[0] == 'devinfo':
                device_type = int(entries[2])
                device_name = entries[3]
            elif entries[0] == 'submit':
                submit_timestamps.append(timestamp)
            elif entries[0] == 'acquire_next_image':
                if frame_idx_curr == args.frame_idx:
                    frame_start_timestamp = timestamp
                if frame_idx_curr == args.frame_idx + 1:
                    frame_stop_timestamp = timestamp - 1e-9
                image_acquire_timestamps.append(timestamp)
                frame_idx_curr += 1
            elif entries[0] == 'profiler_event':
                readback_timestamp = float(entries[2]) * 1e-9
                execution_start_timestamp = float(entries[3]) * 1e-9
                execution_stop_timestamp = float(entries[4]) * 1e-9
                command_index = int(entries[6])
                frame_index = int(entries[7])
                event_name = entries[8]
                event_ranges.append((execution_start_timestamp, execution_stop_timestamp - execution_start_timestamp))
                if command_index in command_to_pipeline_ptr_dict:
                    pipeline_ptr = command_to_pipeline_ptr_dict[command_index]
                    event_infos.append(pipeline_dict[pipeline_ptr])
                else:
                    event_infos.append('')
            elif entries[0] == 'dispatch' or entries[0] == 'dispatch_indirect' or entries[0] == 'draw' \
                    or entries[0] == 'draw_indirect' or entries[0] == 'draw_indirect_count' \
                    or entries[0] == 'draw_indexed' or entries[0] == 'draw_indexed_indirect' \
                    or entries[0] == 'draw_indexed_indirect_count' or entries[0] == 'draw_mesh_tasks' \
                    or entries[0] == 'draw_mesh_tasks_indirect' or entries[0] == 'draw_mesh_tasks_indirect_count' \
                    or entries[0] == 'trace_rays' or entries[0] == 'trace_rays_indirect':
                command_index = int(entries[2])
                offset = 1 if file_format_version > 1 else 0  # Command buffer pointer was added in v2
                pipeline_ptr = entries[offset + 3]
                command_to_pipeline_ptr_dict[command_index] = pipeline_ptr
            elif entries[0] == 'create_pipeline':
                pipeline_ptr = entries[2]
                pipeline_info = entries[3]
                pipeline_dict[pipeline_ptr] = pipeline_info
            elif entries[0] == 'destroy_pipeline':
                pipeline_ptr = entries[2]
                del pipeline_dict[pipeline_ptr]

    # Only plot data from selected frame.
    if args.frame_idx >= 0 and args.plot_only_frame:
        event_ranges, event_infos = filter_time_tuples(
            event_ranges, values=event_infos,
            start_timestamp=frame_start_timestamp, stop_timestamp=frame_stop_timestamp)
        submit_timestamps, _ = filter_time(
            timestamps=submit_timestamps,
            start_timestamp=frame_start_timestamp, stop_timestamp=frame_stop_timestamp)
        image_acquire_timestamps, _ = filter_time(
            timestamps=image_acquire_timestamps,
            start_timestamp=frame_start_timestamp, stop_timestamp=frame_stop_timestamp)


    plt.figure(1, (10, 6))
    plt.title(f'Memory plot ({device_name})')
    plt.xlabel('Time (s)')
    #plt.broken_barh(event_ranges, (-0.2, 0.4))
    #for i in range(len(event_ranges)):
    #    plt.broken_barh([event_ranges[i]], (-0.2, 0.4), facecolors=('black', 'blue'))
    plt.broken_barh(event_ranges, (-0.2, 0.4), facecolors=matplotlib.colors.TABLEAU_COLORS)
    if args.frame_idx >= 0:
        plt.xlim((frame_start_timestamp, frame_stop_timestamp))
    plt.legend()
    plt.tight_layout()
    if args.out is not None:
        plt.savefig(args.out, bbox_inches='tight', pad_inches=0.01)
    plt.show()


if __name__ == '__main__':
    main()
