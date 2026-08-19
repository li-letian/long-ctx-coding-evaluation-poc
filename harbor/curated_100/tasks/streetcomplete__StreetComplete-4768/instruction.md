# streetcomplete__StreetComplete-4768


Support new street parking tagging scheme
The proposal for a [new street parking schema](https://wiki.openstreetmap.org/wiki/Proposed_features/street_parking_revision) will very likely be approved.

Part of the proposal is to deprecate the old schema. Hence, in order to not use deprecated tags, the app must use the new schema too.


**Affected files**
- [StreetParkingParser.kt](https://github.com/streetcomplete/StreetComplete/blob/master/app/src/main/java/de/westnordost/streetcomplete/osm/street_parking/StreetParkingParser.kt) + [tests](https://github.com/streetcomplete/StreetComplete/blob/master/app/src/test/java/de/westnordost/streetcomplete/osm/street_parking/StreetParkingParserKtTest.kt)
- [StreetParkingCreator.kt](https://github.com/streetcomplete/StreetComplete/blob/master/app/src/main/java/de/westnordost/streetcomplete/osm/street_parking/StreetParkingCreator.kt) + [tests](https://github.com/streetcomplete/StreetComplete/blob/master/app/src/test/java/de/westnordost/streetcomplete/osm/street_parking/StreetParkingCreatorKtTest.kt)
- maybe [StreetParking.kt](https://github.com/streetcomplete/StreetComplete/blob/master/app/src/main/java/de/westnordost/streetcomplete/osm/street_parking/StreetParking.kt) + [StreetParkingItem.kt](https://github.com/streetcomplete/StreetComplete/blob/master/app/src/main/java/de/westnordost/streetcomplete/osm/street_parking/StreetParkingItem.kt) + [tests](https://github.com/streetcomplete/StreetComplete/blob/master/app/src/test/java/de/westnordost/streetcomplete/osm/street_parking/StreetParkingKtTest.kt) and [StreetParkingOverlay.kt](https://github.com/streetcomplete/StreetComplete/blob/master/app/src/main/java/de/westnordost/streetcomplete/overlays/street_parking/StreetParkingOverlay.kt) + [StreetParkingOverlayForm.kt](https://github.com/streetcomplete/StreetComplete/blob/master/app/src/main/java/de/westnordost/streetcomplete/overlays/street_parking/StreetParkingOverlayForm.kt) in case new selections should be added or changed

**Implementation**
The parser that parses the old scheme should first be renamed to `OldStreetParkingParser` and be used as a fallback for a while as long as roads that are tagged with the old schema are still around.

<strike>
<b>Coordination required</b>

In the proposal, there was a mention about that a mechanical edit could be done in order to replace the old tags in one go so that data consumers (such as StreetComplete, too) do not need to be able to parse both the new and old schema.

If this is done, implementation & release of a StreetComplete version with parsing for and tagging the old schema replaced must be done in concert with those that do organize the mechanical edit (ping @SupaplexOSM). The mechanical edit should be only done after most users of StreetComplete updated to the new version that tags with the new schema.

If in the end **no** mechanical edit is done, it means that </strike> [ see [comment by @SupaplexOSM](https://github.com/streetcomplete/StreetComplete/issues/4664#issuecomment-1336277631) ] the `OldStreetParkingParser` must stick around probably indefinitely. StreetComplete would then only re-tag to the new tags if the user touches, that is, _changes_ the parking situation on the street. So as long as the parking situation does not change, those streets will not be re-tagged with the new schema.

Whether or not and when a mechanical edit will be done does not block the implementation of this ticket though.
