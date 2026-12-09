let total = 35 * 60;

let progress = document.getElementById("progress");

let timer = document.getElementById("time");

let interval = setInterval(function(){

    total--;

    let min = Math.floor(total/60);

    let sec = total%60;

    timer.innerHTML =
        String(min).padStart(2,'0')
        + ":"
        + String(sec).padStart(2,'0');

    progress.value = 2100-total;

    if(total<=0){

        clearInterval(interval);

        window.location="/results";

    }

},1000);