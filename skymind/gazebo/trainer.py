"""Print a self-contained Gazebo Harmonic velocity test fixture. No downloaded assets."""
from math import atan2, hypot
from pathlib import Path
from xml.sax.saxutils import escape

def visual(name,pose,shape,rgb):
    color = rgb+' 1'
    return f"""<visual name="{escape(name)}"><pose>{pose}</pose><geometry>{shape}</geometry>
    <material><ambient>{color}</ambient><diffuse>{color}</diffuse></material></visual>"""

def box(size):
    return f'<box><size>{size}</size></box>'

def world():
    parts = [visual('shell','0 0 0 0 0 0',box('.24 .16 .11'),'.08 .23 .31'),
             visual('nose','.12 0 0 0 0 0',box('.05 .16 .09'),'1 .33 .04')]
    for i,(x,y) in enumerate([(.2,.2),(.2,-.2),(-.2,.2),(-.2,-.2)]):
        parts.append(visual(f'arm{i}',f'{x/2} {y/2} 0 0 0 {atan2(y,x)}',
                            box(f'{hypot(x,y)} .035 .035'),'.8 .9 .96'))
        parts.append(visual(f'rotor{i}',f'{x} {y} .035 0 0 0',
                            '<cylinder><radius>.105</radius><length>.025</length></cylinder>',
                            '1 .36 .04' if x>0 else '.02 .72 .64'))
    # Appearance only: same SUPER / RViz mesh, no changes to collision,
    # inertial properties, simulator plugins, or control interfaces.
    mesh_path = Path(__file__).resolve().parent / 'meshes' / 'yunque-M.dae'
    if mesh_path.is_file():
        mesh_uri = escape(mesh_path.as_uri())
        parts = [f"<visual name='super_visual'><pose>0 0 0 0 0 0</pose>"
                 f"<geometry><mesh><uri>{mesh_uri}</uri><scale>1 1 1</scale>"
                 f"</mesh></geometry></visual>"]
    floor = [visual('floor','0 0 -.05 0 0 0',box('22 22 .1'),'.19 .25 .31')]
    for i in range(-10,11):
        for k in (0,1):
            floor.append(visual(f'line{k}_{i}',f'{i*k} {i*(1-k)} .001 0 0 {k*1.5707963}',
                                box('20 .018 .002'),'.38 .5 .58'))
    return f"""<sdf version="1.9"><world name="trainer">
    <physics name="step" type="ignored"><max_step_size>0.002</max_step_size><real_time_factor>1</real_time_factor></physics>
    <plugin filename="gz-sim-physics-system" name="gz::sim::systems::Physics"/>
    <plugin filename="gz-sim-scene-broadcaster-system" name="gz::sim::systems::SceneBroadcaster"/>
    <plugin filename="gz-sim-user-commands-system" name="gz::sim::systems::UserCommands"/>
    <light name="sun" type="directional"><direction>-.5 .2 -1</direction><cast_shadows>true</cast_shadows><diffuse>.95 .95 .95 1</diffuse></light>
    <model name="pad"><static>true</static><link name="floor">{''.join(floor)}
    <collision name="base"><pose>0 0 -.05 0 0 0</pose><geometry>{box('22 22 .1')}</geometry></collision></link></model>
    <model name="skymind_sim"><pose>0 0 .12 0 0 0</pose><link name="body">
    <gravity>false</gravity><inertial><mass>1</mass><inertia><ixx>.032</ixx><iyy>.032</iyy><izz>.06</izz></inertia></inertial>
    <collision name="body"><geometry>{box('.62 .62 .24')}</geometry></collision>{''.join(parts)}</link>
    <plugin filename="gz-sim-velocity-control-system" name="gz::sim::systems::VelocityControl">
    <topic>/model/skymind_sim/cmd_vel</topic></plugin>
    <plugin filename="gz-sim-odometry-publisher-system" name="gz::sim::systems::OdometryPublisher">
    <dimensions>3</dimensions><odom_publish_frequency>50</odom_publish_frequency>
    <odom_topic>/model/skymind_sim/odometry</odom_topic></plugin></model></world></sdf>"""

if __name__ == '__main__':
    print(world())
