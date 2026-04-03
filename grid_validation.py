import pandapower as pp
import pandas as pd
import numpy as np

def create_ev_hub_network(sn_mva=0.63):
    net = pp.create_empty_network()

    # Buses
    bus_mt = pp.create_bus(net, vn_kv=15.0, name="MT Bus")
    bus_bt = pp.create_bus(net, vn_kv=0.4, name="BT Bus")

    # External grid
    pp.create_ext_grid(net, bus=bus_mt, vm_pu=1.0)

    # Transformer
    pp.create_transformer_from_parameters(
        net,
        hv_bus=bus_mt,
        lv_bus=bus_bt,
        sn_mva=sn_mva,
        vn_hv_kv=15.0,
        vn_lv_kv=0.4,
        vk_percent=6,
        vkr_percent=1,
        pfe_kw=1,
        i0_percent=0.1
    )

    return net, bus_bt

def validate_timeseries(p_ev_series, baseload_series):

    net, bus_bt = create_ev_hub_network()

    trafo_loading = []
    voltage_bt = []

    for t in range(len(p_ev_series)):

        # Clear loads
        net.load.drop(net.load.index, inplace=True)

        # Baseload
        pp.create_load(net, bus=bus_bt, p_mw=baseload_series.iloc[t] / 1000)

        # EV load
        pp.create_load(net, bus=bus_bt, p_mw=p_ev_series.iloc[t] / 1000)

        pp.runpp(net, numba=False)

        trafo_loading.append(net.res_trafo.loading_percent.iloc[0])
        voltage_bt.append(net.res_bus.vm_pu.loc[bus_bt])

    return pd.DataFrame({
        "trafo_loading_percent": trafo_loading,
        "voltage_pu": voltage_bt
    }) 

def plot_network():
    net, _ = create_ev_hub_network()

    import pandapower.plotting as plot
    plot.simple_plot(net)
