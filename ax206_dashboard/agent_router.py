"""Combine the local adapter with authenticated remote output sessions."""

from ax206_dashboard.local_agent import DiscoveredDisplay
from ax206_dashboard.panels import PanelSighting
from ax206_dashboard.remote_output import output_key, output_ref


class AgentRouter:
    def __init__(self, local, authority):
        self.local = local
        self.authority = authority
        self.agent_id = local.agent_id

    def __getattr__(self, name):
        return getattr(self.local, name)

    def display_ref(self, key):
        return output_ref(key) or self.local.display_ref(key)

    def discover_displays(self):
        result = self.local.discover_displays()
        active = {row['agent_id'] for row in self.authority.inventory() if row['connected']}
        for key in self.authority.outputs.panels():
            ref = output_ref(key)
            if ref.agent_id in active and key in self.authority.outputs.connected:
                result.append(DiscoveredDisplay(PanelSighting(key, None, key), ref))
        return result

    def reconcile_assignments(self, state):
        overlays = state.get('screen_overlays', {})
        intents = {target['panel']['key']: target['revision'] for target in state['targets'].values()
                   if output_ref(target['panel']['key']) is not None
                   and overlays.get(target['panel']['key'], {}).get('enabled', True)}
        mosaic = state['mosaic']
        if mosaic:
            for name, panel in mosaic['panels'].items():
                if (name in mosaic['arrangement']['slots'] and
                        (name not in mosaic['excluded'] or name in mosaic['pending']) and
                        output_ref(panel['key']) is not None):
                    intents[panel['key']] = mosaic['revision']
        self.authority.outputs.reconcile(intents, overlays=overlays, removed=state.get('removed_displays', ()))

    def show_assignment(self, reference, pixels, revision, *, cancelled=None):
        if reference.agent_id == self.agent_id:
            return self.local.show(reference, pixels, cancelled=cancelled)
        return self.authority.outputs.submit(output_key(reference), pixels, revision, cancelled or (lambda: False))

    def overlay_size(self, key):
        return self.authority.outputs.overlay_size(key)

    def show_overlay_assignment(self, key, image, size, revision, cancelled):
        self.authority.outputs.submit(key, image, revision, cancelled, image_size=size)
