"""RC3 trusted local native-workspace client. One private request/result per job."""
import argparse,copy,json,math,os,tempfile
from pathlib import Path
from chemistry_reactor import fixture,digest
from chemistry_transport import Spatial
import chemistry_run_record as runs

def preset(draft):
 if set(draft)!={'dimensions','diffusion','speed','dt','rate'}:raise ValueError('draft fields')
 dim=draft['dimensions']
 if type(dim)!=int or not 1<=dim<=3:raise ValueError('dimensions')
 for k,lo,hi in [('diffusion',0,.1),('speed',-.5,.5),('dt',.00001,.02),('rate',0,5)]:
  if not math.isfinite(draft[k]) or not lo<=draft[k]<=hi:raise ValueError('draft range: '+k)
 n=[16,8 if dim>=2 else 1,4 if dim==3 else 1];h=[1/x for x in n];v=math.prod(h);chem=fixture()
 for r in chem['reactions']:r['k']*=draft['rate']
 rows=[]
 for i in range(math.prod(n)):
  x=i%n[0];rows.append([v*(1.5 if x<8 else .2),v*.2,v*(.2 if x<8 else 1.2),v*.1,v*.05,0,0])
 return dict(schema='rc2/v1',chemistry=chem,n=n,boundary=[0]*3,spacing_m=h,velocity_m_s=[draft['speed'],0,0],diffusion_m2_s=draft['diffusion'],dt_s=draft['dt'],reacting=True,initial_mol=rows)
def make_model(library,config):
 if config.get("schema") in ("calcite-live-capture/v1", "calcite-live-transport/v1"):
  contents = Path(__file__).resolve().parents[2]
  if contents.name == "Contents" and library == str(contents / "Frameworks/transport.dylib"):
   library = contents / "MacOS/physics_sim_open_atmosphere_worker"
 if config.get("schema")=="calcite-live-capture/v1":
  from chemistry_calcite_capture import LiveCapture
  return LiveCapture(library, config)
 if config.get("schema")=="calcite-receiver-reference/v1":
  from chemistry_calcite_receiver import ReceiverReference
  return ReceiverReference(config)
 if config.get("schema")=="calcite-live-transport/v1":
  from chemistry_calcite_live import LiveCalcite
  return LiveCalcite(library, config)
 if config.get("schema")=="calcite-chamber/v1":
  from chemistry_calcite import CalciteChamber
  return CalciteChamber(config)
 if config.get("schema")=="rc8-solved-flow/v1":
  from chemistry_solved_flow import SolvedFlow
  return SolvedFlow(library,config)
 if config.get("schema")=="rc8-combustion-exchange/v1":
  from chemistry_combustion_exchange import CombustionExchange
  return CombustionExchange(config)
 if config.get("schema")=="rc8-combustion/v1":
  from chemistry_combustion import Combustion
  return Combustion(config)
 if config.get("schema")=="rc7-resolved-film-capture/v1":
  from chemistry_resolved_film_capture import ResolvedFilmCapture
  return ResolvedFilmCapture(library,config)
 if config.get("schema")=="rc7-normal-film-capture/v1":
  from chemistry_normal_film_capture import NormalFilmCapture
  return NormalFilmCapture(library,config)
 if config.get("schema")=="rc7-film-capture/v1":
  from chemistry_film_capture import FilmCapture
  return FilmCapture(library,config)
 if config.get("schema")=="rc7-wall-film/v1":
  from chemistry_wall_film import WallFilm
  return WallFilm(library,config)
 if config.get("schema")=="rc7-dynamic-wetting/v1":
  from chemistry_dynamic_wetting import DynamicWetting
  return DynamicWetting(library,config)
 if config.get("schema")=="rc7-wetted-wall/v1":
  from chemistry_wetted_wall import WettedWall
  return WettedWall(library,config)
 if config.get("schema")=="rc7-droplet-deposition/v1":
  from chemistry_droplet_deposition import DropletDeposition
  return DropletDeposition(library,config)
 if config.get("schema")=="rc7-droplet-carrier/v1":
  from chemistry_droplet_carrier import DropletCarrier
  return DropletCarrier(library,config)
 if config.get("schema")=="rc7-settling-droplet/v1":
  from chemistry_settling_droplet import SettlingDroplet
  return SettlingDroplet(library,config)
 if config.get("schema")=="rc7-humid-droplet/v1":
  from chemistry_humid_droplet import HumidDroplet
  return HumidDroplet(library,config)
 if config.get("schema")=="rc7-spherical-droplet/v1":
  from chemistry_spherical_droplet import SphericalDroplet
  return SphericalDroplet(library,config)
 if config.get("schema")=="rc7-stefan-interface/v1":
  from chemistry_stefan_interface import StefanInterface
  return StefanInterface(library,config)
 if config.get("schema")=="rc7-capillary-interface/v1":
  from chemistry_capillary_interface import CapillaryInterface
  return CapillaryInterface(config)
 if config.get("schema")=="rc7-water-surface-pressure/v1":
  from chemistry_water_surface_pressure import WaterSurfacePressure
  return WaterSurfacePressure(library,config)
 if config.get("schema")=="rc7-water-momentum/v1":
  from chemistry_water_momentum import WaterMomentum
  return WaterMomentum(library,config)
 if config.get("schema")=="rc7-water-interface-flow/v1":
  from chemistry_water_interface_flow import FlowingWaterInterface
  return FlowingWaterInterface(library,config)
 if config.get("schema")=="rc7-water-interface/v1":
  from chemistry_water_interface import WaterInterface
  return WaterInterface(library,config)
 if config.get("schema")=="rc7-water/v1":
  from chemistry_water import WaterChamber
  return WaterChamber(library,config)
 if config.get("schema")=="rc7/v1":
  from chemistry_phase import Partition
  return Partition(library,config)
 if config.get("schema")=="rc6/v1":
  from chemistry_aqueous import Aqueous
  return Aqueous(library,config)
 if config.get("schema")=="rc5/v1":
  from chemistry_thermal import ThermalCoupled
  return ThermalCoupled(library,config)
 if config.get("schema")=="rc4/v1":
  from chemistry_flow import Coupled
  return Coupled(library,config)
 return Spatial(library,config)
def resolved_film_preset(library, humidity):
    if type(humidity) not in (int, float) or not math.isfinite(humidity) or not 0 <= humidity <= 100:
        raise ValueError("Initial gas relative humidity must be between 0 and 100%")
    path = Path(__file__).resolve().parents[1] / "data/chemistry/resolved_film_capture_v1.json"
    try:
        config = json.loads(path.read_text())
        if config["schema"] != "rc7-resolved-film-capture/v1":
            raise ValueError("unexpected model schema")
        carrier = config["film"]["carrier"]
        cells = math.prod(carrier["n"])
        carrier["gas_relative_humidity"] = [humidity / 100] * cells
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f"Resolved film preset {path}: {error}") from error
    return make_model(library, config)


def packet(model):
 return dict(schema='rc3-session/v1',config=model.config,checkpoint=model.checkpoint(),report=model.report())
def restore(library,session):
 if set(session)!={'schema','config','checkpoint','report'} or session['schema']!='rc3-session/v1':raise ValueError('session schema')
 m=make_model(library,session['config']);m.restore(session['checkpoint'])
 if session['report']!=m.report():raise ValueError('saved readout mismatch')
 return m

def publish_new(path,value):
 path=Path(path);data=json.dumps(value,allow_nan=False).encode();fd,tmp=tempfile.mkstemp(prefix='.chemistry-',dir=path.parent)
 try:
  with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
  os.link(tmp,path) # complete-file publication, refuses existing target
 finally:os.unlink(tmp)
def restore_run(library, saved):
    session, history = runs.unpack(saved)
    model = restore(library, session)
    if saved["provenance"] != runs.provenance(session):
        raise ValueError("run record adapter identity")
    return model, history


def execute(library, request):
    required = {"token", "action", "args"}
    if (not required <= request.keys() or request.keys() - required - {"record"} or
            type(request["token"]) is not int or request["token"] < 0 or
            type(request.get("record", False)) is not bool):
        raise ValueError("request")
    token, action, args = (request[key] for key in ("token", "action", "args"))
    tracking = request.get("record", False)
    history = None
    if action == "inspect-pmma":
        from chemistry_pmma_comparison import inspect, load_bundle
        return dict(token=token, inspection=inspect(load_bundle(), args["kind"],
                                                   args["index"], args["arm"]))
    if action in ("open", "inspect-record"):
        value = json.loads(Path(args["path"]).read_text())
        if action == "inspect-record":
            runs.unpack(value)
            return dict(token=token, inspection={
                "provenance": value["provenance"], "observations": value["observations"],
                "record_sha256": value["sha256"],
            })
        if value.get("schema") == runs.SCHEMA:
            model, history = restore_run(library, value)
        elif value.get("schema") == "rc3-session/v1":
            model = restore(library, value)
        else:
            model = make_model(library, value)
    elif action == "create":
        model = Spatial(library, preset(args))
    elif action == "create-film":
        model = resolved_film_preset(library, args["humidity_percent"])
    else:
        session = args["session"]
        model = restore(library, session)
        history = args.get("history")
        if history is not None:
            runs.validate_history(history, session["config"], session["report"])
        elif tracking and runs.supported(model.config):
            history = runs.start_history(model.config, session["report"])

        if action == "advance":
            steps = args["steps"]
            if type(steps) is not int or not 0 <= steps <= 1000:
                raise ValueError("batch steps")
            runs.advance(model, steps, history)
        elif action == "reset":
            model = make_model(library, model.config)
            tracking = tracking or history is not None
            history = None
        elif action != "save":
            raise ValueError("action")

    session = packet(model)
    if history is None and tracking and runs.supported(model.config):
        history = runs.start_history(model.config, session["report"])
    if action == "save":
        publish_new(args["path"], runs.record(session, history) if history is not None else session)
    response = dict(token=token, session=session)
    if history is not None:
        response["history"] = history
    return response


def accept(token,response,current):
 """Same publication guard used by the native host: rejected results keep state."""
 return response['session'] if response.get('token')==token and 'session' in response else current

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--library',required=True);p.add_argument('--input',required=True);p.add_argument('--output',required=True);a=p.parse_args()
 request=json.loads(Path(a.input).read_text())
 try:response=execute(a.library,request)
 except (ValueError,KeyError,TypeError,OSError,OverflowError,AttributeError) as e:response=dict(token=request.get('token'),error=str(e))
 publish_new(a.output,response)
if __name__=='__main__':main()
