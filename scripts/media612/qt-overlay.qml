import QtQuick 2.7

Rectangle {
    width: 1280
    height: 720
    color: "black"
    Rectangle {
        x: 48; y: 40; width: 620; height: 100
        radius: 12; color: "#303844"
        Text {
            anchors.centerIn: parent
            text: "Linux 6.12 | Mali + VDEC + audio"
            color: "white"; font.pixelSize: 28
        }
    }
    Rectangle {
        y: 620; width: 100; height: 40
        radius: 8; color: "#45c5e8"
        SequentialAnimation on x {
            loops: Animation.Infinite
            NumberAnimation { from: 48; to: 1120; duration: 3000 }
            NumberAnimation { from: 1120; to: 48; duration: 3000 }
        }
    }
}
