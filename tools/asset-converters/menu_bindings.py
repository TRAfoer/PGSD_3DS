"""Bind the local WB_Setting sound page and WB_GameMenu before UMG layout."""

from copy import deepcopy

from original_widgets import NATIVE, Widgets, package_ref


def _props(document, name):
    return next(obj["Properties"] for obj in document if obj["Name"] == name)


class _MenuWidgets(Widgets):
    def __init__(self, widgets, muted, focus=None):
        # Share read-only assets, translations and fonts. Each page and each
        # instance of a reusable widget gets its own copy of the properties.
        self.__dict__.update(vars(widgets))
        self.widgets = widgets.widgets.copy()
        self.warnings = []
        self.muted = muted
        self.focus = focus

    def _sound(self, document):
        switcher = next(obj for obj in document if obj["Name"] == "UINavSwitcher")
        pages = [page for _, page in self.slots(document, switcher)]
        index = next(i for i, page in enumerate(pages) if page["Name"] == "PageSound")
        switcher["Properties"]["ActiveWidgetIndex"] = index
        sections = next(obj for obj in document if obj["Name"] == "UINavSectionsPanel")
        self.sound_tab = self.slots(document, sections)[index][1]["Name"]
        defaults = _props(document, "Default__WB_Setting_C")
        _props(document, "DescriptionText")["Text"] = defaults["TabDescriptions"][index]

    def _bind(self, instance, template):
        p = instance["Properties"]
        if instance["Type"] == "WB_Common_Frame_C":
            _props(template, "HeadingRoot")["Visibility"] = "ESlateVisibility::HitTestInvisible"
            _props(template, "HeadingTextBlock")["Text"] = p["HeadingText"]
        elif instance["Type"] == "WB_Setting_TabButton_C":
            _props(template, "Label")["Text"] = p["LabelText"]
            if instance["Name"] == self.sound_tab:
                _props(template, "SelectedImage")["Visibility"] = "ESlateVisibility::HitTestInvisible"
        elif instance["Type"] == "WB_Setting_VolumeRow_C":
            # DefaultGame.ini, BCS_DeveloperSettings_UserSettings.DefaultVolume
            # is 100. audio.c changes only the DSP master when muting.
            volume = 0 if self.muted and instance["Name"] == "Row_VolumeMaster" else 100
            _props(template, "Label")["Text"] = p["LabelText"]
            _props(template, "NavText")["Text"] = str(volume)
            _props(template, "Slider")["Value"] = volume / 100
            if self.focus == instance["Name"]:
                style = _props(template, "NavButton")["WidgetStyle"]
                style["Normal"] = style["Hovered"]
                slider = _props(template, "Slider")
                defaults = _props(template, "Default__WB_Setting_VolumeRow_C")
                slider["SliderBarColor"] = defaults["BarHoverColor"]
                slider["SliderHandleColor"] = defaults["HandleHoverColor"]

    def desired(self, document, obj, *args, **kwargs):
        if obj["Type"] == "Slider":
            style = obj["Properties"]["WidgetStyle"]
            thumb = style["NormalThumbImage"]["ImageSize"]
            return thumb["X"], max(thumb["Y"], style["BarThickness"])
        return super().desired(document, obj, *args, **kwargs)

    def _slider(self, obj, rect, source):
        # Use the slot allocated by the volume row's HBox and the serialized
        # horizontal slider style. Value is the normalized thumb position.
        x, y, width, height = rect
        if width <= 0 or height <= 0:
            return
        p = obj["Properties"]
        style = p["WidgetStyle"]
        thumb = style["NormalThumbImage"]
        tw, th = thumb["ImageSize"]["X"], thumb["ImageSize"]["Y"]
        thickness = style["BarThickness"]
        bar = dict(style.get("NormalBarImage", {}), TintColor=p["SliderBarColor"])
        bar.setdefault("DrawAs", "ESlateBrushDrawType::Image")
        self.brush(obj, (x, y + (height - thickness) / 2, width, thickness), bar, source)
        left = x + (width - tw) * p["Value"]
        self.brush(obj, (left, y + (height - th) / 2, tw, th),
                   dict(thumb, TintColor=p["SliderHandleColor"]), source)

    def _walk(self, document, obj, rect, source, *args, **kwargs):
        if obj["Type"] == "Slider":
            return self._slider(obj, rect, source)
        if obj["Type"] not in ("WB_Common_Frame_C", "WB_Setting_TabButton_C",
                               "WB_Setting_VolumeRow_C"):
            return super()._walk(document, obj, rect, source, *args, **kwargs)
        path = package_ref(obj["Class"])
        template = self.widgets[path]
        bound = deepcopy(template)
        self._bind(obj, bound)
        self.widgets[path] = bound
        try:
            return super()._walk(document, obj, rect, source, *args, **kwargs)
        finally:
            self.widgets[path] = template

    def page(self, name):
        path = next(key for key in self.widgets if key.endswith("/" + name))
        document = deepcopy(self.widgets[path])
        self.primitives = []
        hidden = {"BackGuideGlyph", "WB_MainGame_DialogueText"}
        if name == "WB_Setting":
            self._sound(document)
        else:
            # BCS_GameMenuWidget fills these from player progress, inventory
            # and hover state. Reserve the slots without painting sample data.
            hidden.update({
                "CoinText", "GameLevelRoundText", "TurnText", "PlayerLevelText",
                "PlayerLevelMaxText", "XPText", "XPBar", "TrickNewBadge", "SoulPopup",
                "AlcoholMaxValueText", "AlcoholMaxBonusText", "LPValueText", "LPBonusText",
                "InitialHandValueText", "InitialHandBonusText", "HandLimitValueText",
                "HandLimitBonusText",
            })
        for obj in document:
            if obj["Name"] in hidden:
                obj["Properties"]["Visibility"] = "ESlateVisibility::Hidden"
            if obj["Name"] in ("Dim", "InputBlocker"):
                # These full-screen Image widgets tint the default white brush.
                p = obj["Properties"]
                if "Brush" not in p:
                    p["Brush"] = {"DrawAs": "ESlateBrushDrawType::Image",
                                  "TintColor": p.pop("ColorAndOpacity")}
            if obj["Type"] == "WB_UINavButton_Text_C":
                # BackButton overrides just the click sound, keeping the CDO art.
                p = obj["Properties"]
                defaults = self.defaults[package_ref(obj["Class"])]
                style = {**defaults["Button Style"], **p.get("Button Style", {})}
                if obj["Name"] == self.focus:
                    style["Normal"] = style["Hovered"]
                    p["TextDefaultColor"] = defaults["TextNavigatedColor"]
                p["Button Style"] = style
        tree = next(o for o in document if o["Type"] == "WidgetTree")
        root = self.resolve(document, tree["Properties"]["RootWidget"])
        self.walk(document, root, (0, 0, *NATIVE), path)
        if self.warnings:
            raise ValueError(f"{name}: {'; '.join(self.warnings)}")
        return list(self.primitives)


def menu_layers(w, muted):
    menus = _MenuWidgets(w, muted)
    return {"settings_sound": menus.page("WB_Setting"), "pause_menu": menus.page("WB_GameMenu")}


def navigation_layers(w, emit):
    for index, name in enumerate(("TrickListButton", "SettingButton", "TitleButton",
                                  "QuitButton", "BackButton")):
        emit(f"pause_{index}", _MenuWidgets(w, False, name).page("WB_GameMenu"))
    for index, name in enumerate(("Row_VolumeMaster", "Row_VolumeSE", "Row_VolumeBGM",
                                  "Row_VolumeVoice", "DecideButton", "BackButton", "DefaultButton")):
        page = _MenuWidgets(w, False, name).page("WB_Setting")
        # Values and handles move independently. Keep only the source track
        # on each layer. original_hud.c draws the four handles and percentages.
        def dynamic(item):
            if not item["source"].endswith("/WB_Setting_VolumeRow"):
                return False
            if item["source_widget"] == "NavText":
                return True
            if item["source_widget"] == "Slider" and item["rect"][2] == 18:
                assert item["kind"] == "rect" and item["rect"][3] == 26
                return True
            return False
        static = [item for item in page if not dynamic(item)]
        assert len(page) - len(static) == 8
        emit(f"volume_{index}", static)
