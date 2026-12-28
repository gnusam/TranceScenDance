import QtQml
import "combo.js" as H
QtObject { Component.onCompleted: { Qt.callLater(Qt.quit); console.log("\n" + H.run()) } }   // quitter d'abord : le script peut planter
